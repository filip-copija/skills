"""Shared helpers: secret detection, project file listing, IO."""
from __future__ import annotations

import fnmatch
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

DOCS_DIR = "docs/project-guide"
GUIDE_NAME = "project-guide"
NOTES_NAME = "author-notes.md"
PLACEHOLDER = "DO UZUPEŁNIENIA"
REPO_PLACEHOLDER = "<adres repozytorium>"

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", "target", ".next",
    ".nuxt", ".tox", ".mypy_cache", ".ruff_cache", ".pytest_cache", "vendor", "coverage", ".terraform",
    ".idea", ".gradle", "bin", "obj",
}
CODE_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".go", ".rs", ".java", ".kt",
    ".rb", ".php", ".cs", ".scala", ".ex", ".exs", ".swift", ".c", ".h", ".cpp", ".sh", ".ps1", ".sql", ".lua",
}
TEXT_EXTENSIONS = CODE_EXTENSIONS | {
    ".md", ".mdx", ".rst", ".txt", ".json", ".jsonc", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".xml",
    ".html", ".css", ".scss", ".mako", ".j2", ".tf", ".properties", ".gradle", ".csproj", ".sln", ".proto",
    ".graphql", ".prisma", ".lock", ".mk", ".bat", ".cmd", ".ipynb", ".example", ".sample", ".template",
}

# --- secret files ---------------------------------------------------------

ENV_TEMPLATE_WORDS = ("example", "sample", "template", "dist", "defaults")
SECRET_FILE_GLOBS = (
    "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "*.kdbx", "*.ppk", "id_rsa*", "id_dsa*",
    "id_ecdsa*", "id_ed25519*", "credentials", "credentials.*", ".credentials*", "client_secret*.json",
    "service-account*.json", "service_account*.json", "secrets.yml", "secrets.yaml", "secrets.json",
    "secrets.toml", "local.settings.json", "*.tfvars", "*.tfvars.json", "terraform.tfstate*", ".npmrc",
    ".pypirc", ".netrc", "_netrc", ".pgpass", ".htpasswd", ".git-credentials", ".dockercfg", "kubeconfig",
    "*.kubeconfig", "*.ovpn", "appsettings.*.json", "*.publishsettings", "profiles.yml",
)
SECRET_DIRS = {".ssh", ".aws", ".gnupg", ".azure", ".kube"}


def _is_env_file(name: str) -> bool:
    if name in (".env", ".envrc"):
        return True
    if not (name.startswith(".env.") or name.startswith(".env-") or name.endswith(".env")):
        return False
    return not any(word in re.split(r"[.\-_]", name) for word in ENV_TEMPLATE_WORDS)


def is_env_template(path: str | Path) -> bool:
    name = Path(path).name.lower()
    return ".env" in name and not _is_env_file(name) or name in {"env.example", "env.sample", "env.template"}


def is_secret_path(path: str | Path) -> bool:
    parts = [p for p in re.split(r"[\\/]+", str(path).lower()) if p]
    if not parts:
        return False
    name = re.split(r":(?!$)", parts[-1])[0] if not re.fullmatch(r"[a-z]:", parts[-1]) else parts[-1]
    name = name.rstrip(" .")
    if _is_env_file(name):
        return True
    if any(word in re.split(r"[.\-_]", name) for word in ENV_TEMPLATE_WORDS) or name.endswith(".pub"):
        return False
    if any(fnmatch.fnmatchcase(name, pattern) for pattern in SECRET_FILE_GLOBS):
        return Path(name).suffix not in CODE_EXTENSIONS
    if SECRET_DIRS & set(parts[:-1]):
        return True
    return "secrets" in parts[:-1] and Path(name).suffix not in CODE_EXTENSIONS | {".md"}


def glob_matches_secret(pattern: str) -> bool:
    name = re.split(r"[\\/]", pattern.lower())[-1]
    samples = (".env", ".env.local", ".env.production", "id_rsa", "server.pem", "server.key", "x.tfvars")
    return bool(re.search(r"[*?\[]", name) and re.search(r"[a-z]", name)) and any(
        fnmatch.fnmatchcase(sample, name) for sample in samples)


# --- secret values --------------------------------------------------------

MASK = "[SEKRET]"
_KEYWORD = (
    r"(?:password|passwd|passphrase|pwd|secret|token|api[_-]?key|access[_-]?key|account[_-]?key|private[_-]?key"
    r"|signing[_-]?key|encryption[_-]?key|credentials?|dsn|hasł\w*|haslo\w*)"
)
_ASSIGNMENT = re.compile(
    rf"(?P<head>[\w.\-]*{_KEYWORD}[\w.\-]*[\"'`]?\s*(?:[:=]|=>|:=)\s*[\"'`]?)(?P<value>[^\s\"'`,;<>]{{4,}})", re.I
)
_URL_CREDENTIALS = re.compile(r"(?P<head>[a-z][\w+.\-]*://[^\s:/@\"'`]*:)(?P<value>[^\s/\"'`]+)(?=@)", re.I)
_PROVIDER_TOKENS = [
    re.compile(p, flags)
    for p, flags in (
        (r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
        (r"\beyJ[\w-]{8,}\.[\w-]{8,}(?:\.[\w-]+)?", 0),
        (r"\b(?:sk|pk|rk)[-_](?:live|test|ant|proj|svcacct)?[-_]?[\w-]{16,}", 0),
        (r"\bwhsec_[\w+/=]{12,}", 0),
        (r"\b(?:ghp|gho|ghu|ghs|ghr)_\w{20,}|\bgithub_pat_\w{20,}|\bglpat-[\w-]{16,}", 0),
        (r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", 0),
        (r"\bAIza[\w-]{30,}", 0),
        (r"\bxox[abprs]-[\w-]{10,}", 0),
        (r"\b(?:hf|npm|dop_v1|shpat|dckr_pat|pypi)[_-][\w-]{16,}", 0),
        (r"(?<=Bearer )[\w.~+/=-]{12,}|(?<=Basic )[\w+/=]{12,}", re.I),
        (r"(?<=AccountKey=)[^\s;\"']+|(?<=SharedAccessKey=)[^\s;\"']+|(?<=sig=)[\w%]{20,}", 0),
    )
]
_LONG_TOKEN = re.compile(r"[A-Za-z0-9_+\-]{20,}={0,2}")
_HEX = re.compile(r"\b[0-9a-fA-F]{32,}\b")
_UUID = re.compile(r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_HINT_LINE = re.compile(rf"{_KEYWORD}|klucz|sekret|\bpin\b|login|dostęp", re.I)
_MIXED_WORD = re.compile(r"(?<![\w/.\-])(?=[^\s\"'`]*[A-Za-z])(?=[^\s\"'`]*\d)[^\s\"'`,;=()<>\[\]]{8,}")
_PLACEHOLDER = re.compile(
    r"^(?:<.*|\[.*|\$.*|%.*|\{.*|\*+|x{3,}|\.{3,}|change[-_ ]?me.*|your[-_].*|example.*|placeholder.*|sekret|secret"
    r"|token|password|hasło|haslo|user|test-only|none|null|true|false|str|string|int|bytes|required|optional"
    r"|wymagan\w*|opcjonaln\w*|do)$",
    re.I,
)
_NOT_SECRET = re.compile(r"[a-z][\w+.-]*://|\d+[\d.:]*$|[A-Za-z]+\d+(?:\.\d+)+$")  # URL, number, name with version
_CODE_EXPRESSION = re.compile(r"[(\[]|^(?:os|process|config|settings|env|self|cfg|import)\.|^secrets\.", re.I)


def _is_placeholder(value: str) -> bool:
    value = value.strip("\"'`.,;:)|")
    return not value or bool(_PLACEHOLDER.match(value) or _CODE_EXPRESSION.search(value))


def _looks_random(token: str) -> bool:
    core = re.sub(r"[_+=\-]", "", token)
    if len(core) < 20:
        return False
    pieces = re.findall(r"[A-Z]?[a-z]+|[A-Z]+|\d+", core)  # camelCase words are long, random runs are short
    counts = Counter(core)
    entropy = -sum(n / len(core) * math.log2(n / len(core)) for n in counts.values())
    return len(core) / len(pieces) < 2.7 and entropy > 3.2


def secret_spans(text: str, strict: bool = False, known: frozenset[str] = frozenset()) -> list[tuple[int, int, str]]:
    """Return (start, end, kind). Strict mode prefers false positives; use it for sessions.

    `known` holds names that already exist in the repository; the near-keyword rule leaves them alone."""
    spans: list[tuple[int, int, str]] = []
    for pattern in _PROVIDER_TOKENS:
        spans += [(m.start(), m.end(), "provider-token") for m in pattern.finditer(text)]
    for pattern, kind in ((_ASSIGNMENT, "assignment"), (_URL_CREDENTIALS, "url-credentials")):
        for m in pattern.finditer(text):
            if not _is_placeholder(m["value"]):
                spans.append((m.start("value"), m.end("value"), kind))
    spans += [(m.start(), m.end(), "hex") for m in _HEX.finditer(text)]
    spans += [(m.start(), m.end(), "random-token") for m in _LONG_TOKEN.finditer(text) if _looks_random(m.group())]
    if strict:
        spans += [(m.start(), m.end(), "uuid") for m in _UUID.finditer(text)]
        spans += [(m.start(), m.end(), "email") for m in _EMAIL.finditer(text)]
        offset = 0
        for line in text.splitlines(keepends=True):
            if _HINT_LINE.search(line):
                for m in _MIXED_WORD.finditer(line):
                    token = m.group().rstrip(".:!?")
                    if not (_NOT_SECRET.match(token) or token in known or re.sub(r":\d+(?:-\d+)?$", "", token) in known):
                        spans.append((offset + m.start(), offset + m.end(), "near-keyword"))
            offset += len(line)
    return sorted(spans)


def mask(text: str, strict: bool = False, known: frozenset[str] = frozenset()) -> tuple[str, int]:
    out, position, count = [], 0, 0
    for start, end, _ in secret_spans(text, strict, known):
        if end <= position:
            continue
        if start >= position:
            out += [text[position:start], MASK]
            count += 1
        position = end
    return "".join(out) + text[position:], count


# --- project --------------------------------------------------------------


def run_git(project: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(project), *args], capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


def project_root(path: str | Path) -> Path:
    path = Path(path).resolve()
    top = run_git(path, "rev-parse", "--show-toplevel")
    return Path(top.strip()).resolve() if top and top.strip() else path


def list_files(project: Path) -> list[str]:
    """Project files as posix paths. Honours .gitignore; the generated guide is excluded."""
    listed = run_git(project, "ls-files", "-co", "--exclude-standard", "-z")
    if listed is not None:
        names = [n for n in listed.split("\0") if n and (project / n).is_file()]
        names = [n for n in names if not SKIP_DIRS - {"bin", "obj", "env", "build", "target", "dist"} & set(n.split("/")[:-1])]
    else:
        names = []
        for root, dirs, files in os.walk(project):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            names += [(Path(root) / f).relative_to(project).as_posix() for f in files]
    return sorted(set(n for n in names if not n.startswith(DOCS_DIR + "/")))


def read_text(path: Path, limit: int = 1_000_000) -> str:
    """Read a project file. Refuses secret files, also behind symlinks."""
    if is_secret_path(path) or is_secret_path(path.resolve()):
        raise PermissionError(f"refusing to read a secret file: {path.name}")
    if path.stat().st_size > limit:
        return ""
    return path.read_bytes().decode("utf-8", errors="replace")


def is_text_file(name: str) -> bool:
    path = Path(name)
    return path.suffix.lower() in TEXT_EXTENSIONS or not path.suffix or is_env_template(name)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


# --- guide markdown -------------------------------------------------------

SECTION_MARKER = re.compile(r"^<!-- section:([a-z][a-z0-9-]*) -->[ \t]*$", re.M)


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = re.match(r"\A---\n(.*?)\n---\n?", text, re.S)
    if not match:
        return {}, text
    meta = {}
    for line in match[1].splitlines():
        key, separator, value = line.partition(":")
        if separator and re.fullmatch(r"[\w-]+", key.strip()):
            value = value.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1].replace('\\"', '"')
            meta[key.strip()] = value
    return meta, text[match.end():]


def join_frontmatter(meta: dict[str, str], body: str) -> str:
    lines = [key + ': "' + str(value).replace('"', '\\"') + '"' for key, value in meta.items()]
    return "---\n" + "\n".join(lines) + "\n---\n\n" + body.lstrip("\n")


def split_sections(body: str) -> tuple[str, list[tuple[str, str]]]:
    """Return (preamble, [(section id, text without marker)])."""
    marks = list(SECTION_MARKER.finditer(body))
    if not marks:
        return body, []
    sections = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        sections.append((m[1], body[m.end():end].strip("\n")))
    return body[: marks[0].start()], sections


def read_guide(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def is_repo_address(value: str) -> bool:
    return bool(re.match(r"(?:https?://|ssh://|git@)\S+$", value or ""))


def apply_repo(repo: str, text: str) -> str:
    """Put the repository address typed by the author into the clone command."""
    return text.replace(REPO_PLACEHOLDER, repo) if is_repo_address(repo) else text
