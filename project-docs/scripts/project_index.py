"""Static index of a project: manifests, env usage, and a command/path checker."""
from __future__ import annotations

import ast
import fnmatch
import json
import re
import shlex
import sys
from functools import cached_property
from pathlib import Path

from common import (
    CODE_EXTENSIONS, TEXT_EXTENSIONS, is_env_template, is_secret_path, is_text_file, list_files, mask, read_text,
)

IGNORED_ENV = {
    "PATH", "HOME", "USER", "SHELL", "PWD", "TMPDIR", "TEMP", "TMP", "HOSTNAME", "LANG", "LC_ALL", "TERM", "CI",
    "APPDATA", "LOCALAPPDATA", "USERPROFILE", "PYTHONPATH", "VIRTUAL_ENV", "DEV", "PROD", "MODE", "SSR", "BASE_URL",
}
N = r"([A-Z][A-Z0-9_]+)"
_JS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte")
# (extensions, regex, requirement); group 2, when present, is the default value
ENV_PATTERNS = [
    (_JS, rf"(?:process\.env|import\.meta\.env)\.{N}\b(?:\s*(?:\?\?|\|\|)\s*([^,;\n)]+))?", "unknown"),
    (_JS, rf"process\.env\[[\"']{N}[\"']\](?:\s*(?:\?\?|\|\|)\s*([^,;\n)]+))?", "unknown"),
    (_JS, rf"Deno\.env\.get\([\"']{N}[\"']\)", "unknown"),
    ((".go",), rf"os\.(?:Getenv|LookupEnv)\(\"{N}\"\)", "unknown"),
    ((".rs",), rf"(?:env::var(?:_os)?|env!)\(\"{N}\"\)", "unknown"),
    ((".java", ".kt", ".scala"), rf"System\.getenv\(\"{N}\"\)", "unknown"),
    ((".java", ".kt", ".properties", ".yml", ".yaml"), rf"(?<!\$)\$\{{{N}(?::([^}}]*))?\}}", "compose"),
    ((".rb",), rf"ENV\[[\"']{N}[\"']\]", "unknown"),
    ((".rb",), rf"ENV\.fetch\([\"']{N}[\"'](?:,\s*([^)]+))?\)", "required"),
    ((".php",), rf"(?:getenv|env)\([\"']{N}[\"'](?:,\s*([^)]+))?\)", "unknown"),
    ((".cs",), rf"GetEnvironmentVariable\(\"{N}\"\)", "unknown"),
    ((".sh",), rf"\$\{{{N}:\?", "required"),
    ((".sh",), rf"\$\{{{N}:-([^}}]*)\}}", "optional"),
]
ENV_CALLS = {"getenv", "env", "config"}
WELL_KNOWN_TOOLS = {
    "git", "curl", "wget", "docker", "podman", "psql", "ssh", "cd", "ls", "cat", "mkdir", "echo", "export", "source",
    "open", "start", "xdg-open", "head", "tail", "grep", "jq", "code", "kubectl", "helm", "terraform", "az", "aws",
    "gcloud", "gh", "createdb", "redis-cli", "mysql", "sqlcmd", "sudo", "touch", "Get-Content", "Copy-Item", "New-Item",
    "Set-Location", "winget", "brew", "apt", "apt-get", "uvx", "openssl", "claude",
    "printf", "cut", "sort", "sed", "awk", "tr", "find", "chmod", "ln", "tar", "unzip", "tee", "sleep",
}
PACKAGE_BUILTINS = {
    "install", "i", "ci", "add", "remove", "update", "outdated", "audit", "exec", "dlx", "init", "publish", "link",
    "why", "list", "ls", "store", "corepack", "create",
}
PYTHON_TOOLS = {
    "pytest", "alembic", "uvicorn", "gunicorn", "ruff", "black", "mypy", "flake8", "celery", "flask", "django-admin",
    "streamlit", "dbt", "airflow", "hypercorn", "tox", "nox", "pre-commit", "isort", "pylint", "pyright", "locust",
}


def _env_from_python(source: str) -> list[tuple[str, int, str, str | None]]:
    """Return (name, line, requirement, default) using the syntax tree."""
    found = []

    def literal(node: ast.AST | None) -> str | None:
        return None if node is None else ast.unparse(node)

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Subscript) and ast.unparse(node.value) in {"os.environ", "environ"}:
            key = node.slice
            if isinstance(key, ast.Constant) and isinstance(key.value, str) and isinstance(node.ctx, ast.Load):
                found.append((key.value, node.lineno, "required", None))
        elif isinstance(node, ast.Call) and node.args:
            key, function = node.args[0], ast.unparse(node.func)
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str) and re.fullmatch(N, key.value)):
                continue
            extra = node.args[1] if len(node.args) > 1 else None
            extra = extra or next((k.value for k in node.keywords if k.arg == "default"), None)
            if function in {"os.getenv", "getenv", "os.environ.get", "environ.get"}:
                found.append((key.value, node.lineno, "optional" if extra else "unknown", literal(extra)))
            elif function.split(".")[0] in ENV_CALLS:
                found.append((key.value, node.lineno, "optional" if extra else "required", literal(extra)))
        elif isinstance(node, ast.ClassDef) and any("BaseSettings" in ast.unparse(b) for b in node.bases):
            prefix = ""
            match = re.search(r"env_prefix\s*=\s*['\"]([^'\"]*)", ast.unparse(node))
            if match:
                prefix = match[1]
            for item in node.body:
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    if item.target.id == "model_config":
                        continue
                    text = literal(item.value)
                    alias = re.search(r"(?:validation_alias|alias|env)\s*=\s*['\"](\w+)", text or "")
                    name = alias[1] if alias else (prefix + item.target.id)
                    required = item.value is None or bool(re.match(r"Field\((?:\.\.\.|(?!default).*alias)", text or ""))
                    found.append((name.upper(), item.lineno, "required" if required else "optional", text))
    return found


class ProjectIndex:
    def __init__(self, root: Path):
        self.root = root
        everything = list_files(root)
        self.secret_files = [f for f in everything if is_secret_path(f) or is_secret_path((root / f).resolve())]
        self.files = [f for f in everything if f not in set(self.secret_files)]
        self.file_set = set(self.files)
        self.dirs = {p.as_posix() for f in self.files for p in Path(f).parents if p.as_posix() != "."}
        self._cache: dict[str, str] = {}

    def text(self, name: str) -> str:
        if name not in self._cache:
            self._cache[name] = read_text(self.root / name)
        return self._cache[name]

    def named(self, *names: str) -> list[str]:
        return [f for f in self.files if Path(f).name in names]

    # --- manifests ---

    @cached_property
    def package_scripts(self) -> dict[str, dict[str, str]]:
        result = {}
        for name in self.named("package.json"):
            try:
                result[name] = json.loads(self.text(name)).get("scripts") or {}
            except (ValueError, AttributeError):
                result[name] = {}
        return result

    def _parse_make(self, name: str) -> dict[str, str]:
        targets: dict[str, str] = {}
        current = None
        for line in self.text(name).splitlines():
            match = re.match(r"^([A-Za-z0-9][\w./-]*)(?:\s+[\w./-]+)*\s*::?(?!=)", line)
            if match:
                current = match[1]
                targets.setdefault(current, "")
            elif current and line.startswith("\t"):
                targets[current] = (targets[current] + "\n" + line.strip()).strip()
            elif line.strip():
                current = None
        return targets

    @cached_property
    def make_targets(self) -> dict[str, dict[str, str]]:
        """Targets per Makefile, together with the files it includes."""
        result = {}
        for name in self.named("Makefile", "makefile", "GNUmakefile"):
            targets = self._parse_make(name)
            folder = Path(name).parent.as_posix()
            for included in re.findall(r"^-?s?include[ \t]+(.+)$", self.text(name), re.M):
                for pattern in included.split():
                    wanted = pattern if folder == "." else f"{folder}/{pattern}"
                    for file in self.files:
                        if fnmatch.fnmatchcase(file, wanted):
                            targets = {**self._parse_make(file), **targets}
            result[name] = targets
        return result

    @cached_property
    def task_targets(self) -> dict[str, list[str]]:
        result = {}
        for name in self.named("justfile", "Justfile", ".justfile"):
            result[name] = re.findall(r"^@?([\w-]+)(?:\s+[^:=\n]*)?:(?!=)", self.text(name), re.M)
        for name in self.named("Taskfile.yml", "Taskfile.yaml"):
            block = re.search(r"^tasks:\s*\n((?:[ \t]+.*\n?|\s*\n)+)", self.text(name), re.M)
            result[name] = re.findall(r"^ {2}([\w:-]+):", block[1], re.M) if block else []
        return result

    @cached_property
    def python_scripts(self) -> list[str]:
        names = []
        for name in self.named("pyproject.toml"):
            for block in re.findall(
                r"^\[(?:project\.scripts|tool\.poetry\.scripts|tool\.poe\.tasks|tool\.taskipy\.tasks)\]\n((?:(?!\[).*\n?)*)",
                self.text(name), re.M,
            ):
                names += re.findall(r"^\s*[\"']?([\w.-]+)[\"']?\s*=", block, re.M)
        return names

    @cached_property
    def dependencies(self) -> set[str]:
        found: set[str] = set()
        for name in self.files:
            base = Path(name).name
            if re.fullmatch(r"requirements[\w.-]*\.(txt|in)|constraints\.txt", base):
                found |= {m.lower() for m in re.findall(r"^\s*([A-Za-z0-9][\w.-]*)", self.text(name), re.M)}
            elif base in {"pyproject.toml", "setup.cfg", "setup.py", "Pipfile", "environment.yml"}:
                found |= {m.lower() for m in re.findall(r"[\"'\s]([A-Za-z][\w.-]*)(?=\[|[<>=~! ]|\"|')", self.text(name))}
            elif base == "package.json":
                try:
                    data = json.loads(self.text(name))
                    found |= {d.lower() for k in ("dependencies", "devDependencies") for d in (data.get(k) or {})}
                except ValueError:
                    pass
        return found

    def _parse_compose(self, name: str) -> dict[str, dict]:
        services: dict[str, dict] = {}
        section, service, indent = None, None, None
        for line in self.text(name).splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            depth = len(line) - len(line.lstrip())
            if depth == 0:
                section, service, indent = line.split(":")[0].strip(), None, None
            elif section == "services":
                indent = indent or depth
                match = re.match(r"\s*([\w.-]+):", line)
                if depth == indent and match:
                    service = services.setdefault(match[1], {"ports": [], "image": None})
                elif service is not None:
                    port = re.match(r"\s*-\s*[\"']?((?:[\d.]+:)?\d+:\d+)", line)
                    image = re.match(r"\s*image:\s*(\S+)", line)
                    if port:
                        service["ports"].append(port[1])
                    if image:
                        service["image"] = image[1]
        return services

    @cached_property
    def compose(self) -> dict[str, dict]:
        names = [f for f in self.files if re.fullmatch(r"(docker-)?compose[\w.-]*\.ya?ml", Path(f).name)]
        return {name: self._parse_compose(name) for name in names}

    @cached_property
    def ci_commands(self) -> list[dict]:
        found = []
        for name in self.files:
            if name.startswith(".github/workflows/") or Path(name).name in {".gitlab-ci.yml", "azure-pipelines.yml"}:
                for i, line in enumerate(self.text(name).splitlines(), 1):
                    match = re.match(r"\s*-?\s*(?:run|script|bash):\s*(?![|>]\s*$)(.+)", line)
                    if match:
                        found.append({"source": f"{name}:{i}", "command": mask(match[1].strip())[0]})
        return found

    @cached_property
    def ci_secrets(self) -> list[dict]:
        """Names of secrets and variables that CI expects in the repository settings."""
        found: dict[str, dict] = {}
        for name in self.files:
            if name.startswith(".github/workflows/"):
                for kind, key in re.findall(r"\b(secrets|vars)\.([A-Za-z_][A-Za-z0-9_]*)", self.text(name)):
                    if key != "GITHUB_TOKEN":
                        found.setdefault(key, {"name": key, "kind": kind[:-1] if kind == "secrets" else "variable",
                                               "source": name})
        return sorted(found.values(), key=lambda item: item["name"])

    # --- environment variables ---

    @cached_property
    def env_usage(self) -> dict[str, list[dict]]:
        usage: dict[str, list[dict]] = {}

        def add(name: str, file: str, line: int, requirement: str, default: str | None, guess: bool = False) -> None:
            if name in IGNORED_ENV or name.startswith(("GITHUB_", "RUNNER_", "npm_")):
                return
            if default is not None:
                default = mask(f"{name}={default.strip()}")[0].partition("=")[2]
            entry = {"source": f"{file}:{line}", "requirement": requirement, "default": default}
            if guess:
                entry["guess"] = True
            if entry not in usage.setdefault(name, []):
                usage[name].append(entry)

        for file in self.files:
            suffix = Path(file).suffix.lower()
            if suffix not in TEXT_EXTENSIONS or suffix in {".md", ".lock"}:
                continue
            text = self.text(file)
            if suffix == ".py":
                try:
                    for item in _env_from_python(text):
                        add(item[0], file, *item[1:])
                except SyntaxError:
                    pass
                continue
            for extensions, pattern, requirement in ENV_PATTERNS:
                if suffix not in extensions or (requirement == "compose" and file.startswith(".github/")):
                    continue
                for m in re.finditer(pattern, text):
                    default = m[2].lstrip("-") if m.re.groups > 1 and m[2] else None
                    kind = "optional" if default is not None else requirement
                    kind = "required" if kind == "compose" else kind
                    add(m[1], file, text.count("\n", 0, m.start()) + 1, kind, default)
            if suffix in _JS:
                for m in re.finditer(r"\{([^{}]+)\}\s*=\s*process\.env\b", text):
                    for part in re.findall(rf"\b{N}\b(?:\s*=\s*([^,}}]+))?", m[1]):
                        line = text.count("\n", 0, m.start()) + 1
                        add(part[0], file, line, "optional" if part[1] else "unknown", part[1] or None)
                # A schema validated against the whole environment (zod, envalid, t3-env). Keys are a guess.
                if re.search(r"(?:process\.env|import\.meta\.env)\s*(?:[,)}]|$)|\b(?:createEnv|cleanEnv)\(", text, re.M):
                    keys = rf"(?:^|[{{,])\s*{N}\s*:\s*([^\n]*?)(?=,\s*[A-Z][A-Z0-9_]+\s*:|\n|$)"
                    for m in re.finditer(keys, text, re.M):
                        optional = re.search(r"\.optional\(|\.default\(|default\s*:", m[2])
                        line = text.count("\n", 0, m.start(1)) + 1
                        add(m[1], file, line, "optional" if optional else "required", None, guess=True)
        return usage

    @cached_property
    def env_examples(self) -> dict[str, list[dict]]:
        declared: dict[str, list[dict]] = {}
        for file in self.files:
            if not is_env_template(file):
                continue
            comments: list[str] = []
            for number, line in enumerate(self.text(file).splitlines(), 1):
                match = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*)", line)
                if match:
                    value = mask(f"{match[1]}={match[2]}")[0].partition("=")[2]
                    declared.setdefault(match[1], []).append(
                        {"source": f"{file}:{number}", "example": value, "comment": " ".join(comments)}
                    )
                    comments = []
                elif line.strip().startswith("#"):
                    comments.append(line.strip("# ").strip())
                else:
                    comments = []
        return declared

    def env_report(self) -> dict:
        variables = {}
        for name in sorted(set(self.env_usage) | set(self.env_examples)):
            uses = self.env_usage.get(name, [])
            runtime = [u for u in uses if not re.search(r"(^|/)(tests?|__tests__|spec)/|conftest|\.test\.|\.spec\.", u["source"])]
            kinds = {u["requirement"] for u in runtime}
            declared = self.env_examples.get(name, [])
            variables[name] = {
                "required": "required" if "required" in kinds else "optional" if "optional" in kinds
                else "unknown" if kinds else "unused",
                "used_in": uses,
                "declared_in": declared,
                "tests_only": bool(uses) and not runtime,
                # False when the only evidence is a guessed schema key: confirm it in the code yourself.
                "certain": bool(declared) or any(not u.get("guess") for u in uses),
            }
        loose = [n for n, v in variables.items() if not v["declared_in"] and not v["tests_only"]]
        return {
            "variables": variables,
            "missing_in_example": [n for n in loose if variables[n]["certain"]],
            "check_manually": [n for n in loose if not variables[n]["certain"]],
            "unused_in_code": [n for n, v in variables.items() if v["declared_in"] and not v["used_in"]],
        }

    # --- search ---

    @cached_property
    def code_blob(self) -> str:
        names = [f for f in self.files if is_text_file(f) and Path(f).suffix.lower() not in {".md", ".lock"}]
        return "\n".join(self.text(f) for f in names)

    def path_exists(self, token: str, base: str = ".") -> bool:
        token = token.replace("\\", "/").rstrip("/")
        token = re.sub(r"^\./", "", token)
        joined = token if base in (".", "") else f"{base}/{token}"
        return token in ("", ".") or joined in self.file_set or joined in self.dirs

    # --- commands ---

    def check_command(self, command: str, cwd: str = ".") -> list[tuple[str, str]]:
        """Return (status, message) pairs. Status: ok, missing, unverified."""
        command = re.sub(r"<[^<>\n]+>", "PLACEHOLDER", command.strip())
        command = re.sub(r"^(?:\$|PS>|>|%)\s+", "", command)
        substitution = re.fullmatch(r"\w+=\$\((.*)\)", command, re.S)
        command = substitution[1] if substitution else command
        results = []
        for part in re.split(r"\s*(?:&&|\|\||;|\|)\s*(?=(?:[^\"']*[\"'][^\"']*[\"'])*[^\"']*$)", command):
            if not part or part.startswith("#"):
                continue
            try:
                words = shlex.split(part, comments=True, posix=True)
            except ValueError:
                results.append(("unverified", f"cannot parse: {part}"))
                continue
            while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
                words.pop(0)
            if words:
                status, message = self._check_words(words, cwd)
                results.append((status, message or part))
                if words[0] in {"cd", "Set-Location"} and len(words) > 1 and status == "ok" and "PLACEHOLDER" not in words[1]:
                    cwd = "." if self.path_exists(words[1]) and words[1] in (".", "./") else (
                        words[1].strip("./") if cwd == "." else f"{cwd}/{words[1]}")
        return results or [("ok", command)]

    def _nearest(self, table: dict[str, object], cwd: str) -> list[str]:
        """Manifest in cwd, otherwise every manifest of that kind."""
        here = [n for n in table if Path(n).parent.as_posix() == cwd]
        return here or list(table)

    def _file(self, name: str, cwd: str) -> tuple[str, str]:
        if "PLACEHOLDER" in name:
            parent = Path(name.replace("\\", "/")).parent.as_posix()
            return ("ok", "") if self.path_exists(parent, cwd) else ("missing", f"no such directory: {parent}")
        return ("ok", "") if self.path_exists(name, cwd) else ("missing", f"no such file: {name}")

    def _python_module(self, module: str, cwd: str) -> tuple[str, str]:
        path = module.replace(".", "/")
        for base in (cwd, "src" if cwd == "." else f"{cwd}/src"):
            if self.path_exists(path + ".py", base) or self.path_exists(path + "/__main__.py", base):
                return "ok", ""
        top = module.split(".")[0]
        if self.path_exists(top, cwd) or self.path_exists(top + ".py", cwd):
            return "missing", f"no such module: {module}"
        if top in sys.stdlib_module_names or top == "pip" or top.replace("_", "-") in self.dependencies | {"pytest"}:
            return "ok", ""
        return "missing", f"module not in project or dependencies: {module}"

    def _check_words(self, words: list[str], cwd: str) -> tuple[str, str]:
        tool, args = words[0], words[1:]
        plain = [a for a in args if not a.startswith("-")]
        if tool in {"sudo", "time", "npx", "bunx"} and args:
            return self._check_words(args, cwd) if tool in {"sudo", "time"} else ("ok", "")
        if tool in {"uv", "poetry", "pipenv", "pdm", "hatch"}:
            if args[:1] == ["run"] and len(args) > 1:
                rest = args[1:]
                while rest and rest[0].startswith("-"):
                    rest = rest[1:]
                if rest and rest[0].endswith(".py"):
                    return self._file(rest[0], cwd)
                return self._check_words(rest, cwd) if rest else ("ok", "")
            has_manifest = any(self.named("pyproject.toml", "Pipfile", "requirements.txt"))
            return ("ok", "") if has_manifest else ("missing", f"{tool}: no Python manifest")
        if tool in {"make", "gmake"}:
            files, folder, wanted, i = [], cwd, [], 0
            while i < len(args):
                if args[i] in {"-f", "--file", "--makefile", "-C", "--directory"} and i + 1 < len(args):
                    if args[i] in {"-C", "--directory"}:
                        folder = args[i + 1].strip("./") if folder == "." else f"{folder}/{args[i + 1]}"
                    else:
                        files.append(args[i + 1])
                    i += 2
                    continue
                if not args[i].startswith("-") and "=" not in args[i]:
                    wanted.append(args[i])
                i += 1
            for file in files:
                if self._file(file, folder)[0] != "ok":
                    return self._file(file, folder)
            if files:
                targets = {t for f in files for t in self._parse_make(f if folder == "." else f"{folder}/{f}")}
            elif not self.make_targets:
                return "missing", "no Makefile"
            else:
                targets = {t for n in self._nearest(self.make_targets, folder or ".") for t in self.make_targets[n]}
            bad = [t for t in wanted if t not in targets and t != "PLACEHOLDER"]
            return ("missing", f"no make target: {', '.join(bad)}") if bad else ("ok", "")
        if tool in {"just", "task"} and self.task_targets:
            targets = {t for names in self.task_targets.values() for t in names}
            bad = [t for t in plain[:1] if t not in targets]
            return ("missing", f"no {tool} recipe: {bad[0]}") if bad else ("ok", "")
        if tool in {"npm", "pnpm", "yarn", "bun"}:
            return self._check_package_script(tool, args, cwd)
        if tool in {"docker-compose", "docker"}:
            return self._check_docker(tool, args, cwd)
        if tool in {"python", "python3", "py"}:
            if "-m" in args and args.index("-m") + 1 < len(args):
                position = args.index("-m") + 1
                if args[position] in PYTHON_TOOLS:
                    return self._check_words(args[position:], cwd)
                return self._python_module(args[position], cwd)
            if "-c" in args or not plain:
                return "ok", ""
            return self._file(plain[0], cwd)
        if tool == "node":
            return self._file(plain[0], cwd) if plain else ("ok", "")
        if tool in {"pip", "pip3"}:
            for flag in ("-r", "--requirement", "-c"):
                if flag in args and args.index(flag) + 1 < len(args):
                    return self._file(args[args.index(flag) + 1], cwd)
            return "ok", ""
        if tool in {"bash", "sh", "pwsh", "powershell"} and plain:
            return self._file(plain[0], cwd)
        if tool in {"cp", "mv", "copy", "Copy-Item"} and plain:
            return self._file(plain[0], cwd)
        if tool in {"cd", "Set-Location"} and plain:
            return self._file(plain[0], cwd) if plain[0] not in {"..", "~", "-"} else ("ok", "")
        if tool in PYTHON_TOOLS:
            return self._check_python_tool(tool, args, plain, cwd)
        if re.match(r"\.{1,2}[\\/]", tool) or tool.endswith((".sh", ".ps1", ".py")):
            return self._file(tool, cwd)
        if tool in self.python_scripts or tool in WELL_KNOWN_TOOLS or tool == "PLACEHOLDER":
            return "ok", ""
        if tool in {"go", "cargo", "dotnet", "mvn", "gradle", "bundle", "rails", "composer", "php", "mix", "deno"}:
            paths = [a for a in plain[1:] if a.startswith("./") and "..." not in a]
            return self._file(paths[0], cwd) if paths else ("ok", "")
        return "unverified", f"unknown tool: {tool}"

    def _check_package_script(self, tool: str, args: list[str], cwd: str) -> tuple[str, str]:
        if not self.package_scripts:
            return "missing", f"{tool}: no package.json"
        other_package = {"--filter", "-F", "--prefix", "-C", "--cwd", "--dir", "-w", "--workspace"}
        everywhere = {"-r", "--recursive", "-ws", "--workspaces", "-A", "--all"}
        words, scoped, i = [], False, 0
        while i < len(args) and args[i] != "--":
            if args[i] in other_package:
                scoped, i = True, i + 1
            elif args[i] in everywhere or args[i].split("=")[0] in other_package:
                scoped = True
            elif not args[i].startswith("-"):
                words.append(args[i])
            i += 1
        if tool == "yarn" and words[:1] == ["workspace"] and len(words) > 2:
            scoped, words = True, words[2:]
        explicit = words[:1] in (["run"], ["run-script"])
        name = words[1] if explicit and len(words) > 1 else (words or ["install"])[0]
        tables = self.package_scripts if scoped else self._nearest(self.package_scripts, cwd)
        scripts = {s for n in tables for s in self.package_scripts[n]}
        if name in scripts or (not explicit and name in PACKAGE_BUILTINS) or name == "PLACEHOLDER":
            return "ok", ""
        if tool == "bun" and re.search(r"\.[cm]?[jt]sx?$", name):
            return self._file(name, cwd)
        return "missing", f"no package script: {name}"

    def _check_python_tool(self, tool: str, args: list[str], plain: list[str], cwd: str) -> tuple[str, str]:
        if tool not in self.dependencies and tool not in self.code_blob:
            return "missing", f"tool not in dependencies: {tool}"
        if tool in {"uvicorn", "gunicorn", "hypercorn"}:
            target = next((a for a in plain if ":" in a and not a[0].isdigit()), None)
            if target:
                module, _, attribute = target.partition(":")
                status = self._python_module(module, cwd)
                if status[0] != "ok":
                    return status
                path = module.replace(".", "/") + ".py"
                source = next((self.text(f) for f in self.files if f == path or f.endswith("/" + path)), "")
                if source and not re.search(rf"\b{re.escape(attribute.split('(')[0])}\b", source):
                    return "missing", f"{module} has no attribute {attribute}"
        if tool == "alembic" and not self.named("alembic.ini"):
            return "missing", "no alembic.ini"
        if tool == "pytest":
            for path in (p.split("::")[0] for p in plain):
                if ("/" in path or path.endswith(".py")) and self._file(path, cwd)[0] != "ok":
                    return self._file(path, cwd)
        return "ok", ""

    def _check_docker(self, tool: str, args: list[str], cwd: str) -> tuple[str, str]:
        if tool == "docker":
            if args[:1] != ["compose"]:
                for flag in ("-f", "--file"):
                    if args[:1] == ["build"] and flag in args:
                        return self._file(args[args.index(flag) + 1], cwd)
                if args[:1] == ["build"] and not any(Path(f).name.startswith("Dockerfile") for f in self.files):
                    return "missing", "no Dockerfile"
                return "ok", ""
            args = args[1:]
        services = {s for table in self.compose.values() for s in table}
        i, command, named_file = 0, None, False
        while i < len(args):
            if args[i] in {"-f", "--file", "--env-file", "-p", "--project-name", "--profile"} and i + 1 < len(args):
                if args[i] in {"-f", "--file"}:
                    if self._file(args[i + 1], cwd)[0] != "ok":
                        return self._file(args[i + 1], cwd)
                    file = args[i + 1].replace("\\", "/").lstrip("./")
                    services |= set(self._parse_compose(file if cwd == "." else f"{cwd}/{file}"))
                    named_file = True
                i += 2
            elif args[i].startswith("-"):
                i += 1
            else:
                command = args[i]
                break
        if not self.compose and not named_file:
            return "missing", "no compose file"
        rest = args[i + 1:]
        takes_value = {"-u", "--user", "-e", "--env", "-w", "--workdir", "--name", "-v", "--volume", "-p", "--scale",
                       "--tail", "-n", "--since", "-t", "--timeout"}
        names, j = [], 0
        while j < len(rest):
            if rest[j] in takes_value:
                j += 2
            elif rest[j].startswith("-"):
                j += 1
            elif command in {"exec", "run"}:
                if rest[j] not in services and rest[j] != "PLACEHOLDER":
                    return "missing", f"no compose service: {rest[j]}"
                inner = rest[j + 1:]
                if inner and not inner[0].startswith("-"):
                    status = self._check_words(inner, ".")
                    return status if status[0] == "missing" else ("ok", "")
                return "ok", ""
            else:
                names.append(rest[j])
                j += 1
        if command in {"up", "down", "logs", "restart", "stop", "start", "build", "pull", "ps", "rm"}:
            bad = [n for n in names if n not in services and n != "PLACEHOLDER"]
            if bad:
                return "missing", f"no compose service: {', '.join(bad)}"
        return "ok", ""


SHELL_LANGUAGES = {"bash", "sh", "shell", "zsh", "console", "powershell", "ps1", "pwsh", "cmd", "bat"}
INLINE_COMMAND = re.compile(
    r"^(?:make|npm|pnpm|yarn|bun|npx|docker(?:-compose)?|python3?|pip3?|uv|poetry|pytest|alembic|uvicorn|just|go|cargo"
    r"|dotnet|cp|\./[\w./-]+)\s+\S"
)


def _open_quote(command: str) -> bool:
    try:
        shlex.split(command)
    except ValueError as error:
        return "closing quotation" in str(error)
    return False


def iter_commands(markdown: str):
    """Yield (line number, command, cwd) from shell blocks and inline code."""
    language, cwd, pending, start = None, ".", "", 0
    for number, line in enumerate(markdown.splitlines(), 1):
        fence = re.match(r"^\s*(?:```|~~~)\s*([\w+-]*)", line)
        if fence:
            if language is None:
                language, cwd, pending = fence[1].lower() or "text", ".", ""
            else:
                language = None
            continue
        if language is None:
            for code in re.findall(r"(?<!`)`([^`\n]+)`(?!`)", line):
                if INLINE_COMMAND.match(code):
                    yield number, code, "."
        elif language in SHELL_LANGUAGES:
            stripped = line.strip()
            if language == "console" and not pending and not re.match(r"^(?:\$|PS>|>)\s", stripped):
                continue
            if not stripped or stripped.startswith("#"):
                continue
            start = start if pending else number
            pending += stripped
            if pending.endswith("\\") or pending.endswith("`"):
                pending = pending[:-1] + " "
                continue
            if _open_quote(pending) and number - start < 20:
                pending += "\n"
                continue
            yield start, pending, cwd
            moved = re.match(r"^(?:cd|Set-Location)\s+([^\s<]+)$", pending)
            if moved:
                cwd = moved[1].strip("./") or "."
            pending = ""


__all__ = ["CODE_EXTENSIONS", "ProjectIndex", "iter_commands", "SHELL_LANGUAGES"]
