"""Validate the facts file and the generated guide against the project."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from common import (
    CODE_EXTENSIONS, DOCS_DIR, NOTES_NAME, PLACEHOLDER, TEXT_EXTENSIONS, is_repo_address, is_secret_path, project_root,
    read_guide, run_git, secret_spans, split_frontmatter, split_sections, write_json,
)
from merge_docs import cells, digest, split_env_table
from project_index import SHELL_LANGUAGES, ProjectIndex, iter_commands

SCHEMA = Path(__file__).resolve().parent.parent / "schemas" / "project-facts.schema.json"
REQUIRED_META = ("title", "description", "author", "date", "commit", "repo")
REQUIRED_SECTIONS = ("overview", "quickstart", "map", "gaps")
KNOWN_SECTIONS = {
    "overview", "quickstart", "requirements", "env", "architecture", "map", "daily", "deployment", "decisions",
    "problems", "glossary", "gaps",
}
HARD_SOURCES = {"code", "env_example", "git", "executed", "author"}
EXTERNAL_TOOLS = {
    "git", "curl", "wget", "docker", "make", "openssl", "psql", "jq", "kubectl", "helm", "terraform", "az", "aws",
    "gcloud", "gh", "node", "npm", "pnpm", "yarn", "bun", "python", "python3", "uv", "poetry", "go", "cargo", "dotnet",
    "java", "mvn", "gradle", "sqlcmd", "redis-cli", "mysql", "just", "task",
}
QUOTE_WORDS = 9


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.notes: list[str] = []

    def error(self, message: str) -> None:
        if message not in self.errors:
            self.errors.append(message)

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)


# --- facts ----------------------------------------------------------------


def check_schema(value, schema: dict, root: dict, where: str, report: Report) -> None:
    """The subset of JSON Schema used by project-facts.schema.json."""
    if "$ref" in schema:
        schema = root["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    expected = types[schema["type"]]
    if not isinstance(value, expected):
        report.error(f"{where}: expected {schema['type']}")
        return
    if "enum" in schema and value not in schema["enum"]:
        report.error(f"{where}: {value!r} not in {schema['enum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            report.error(f"{where}: too short")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            report.error(f"{where}: does not match {schema['pattern']}")
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            report.error(f"{where}: needs at least {schema['minItems']} item(s)")
        for i, item in enumerate(value):
            check_schema(item, schema.get("items", {}), root, f"{where}[{i}]", report)
    elif isinstance(value, dict):
        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                report.error(f"{where}: missing field {name}")
        for name, item in value.items():
            if name in properties:
                check_schema(item, properties[name], root, f"{where}.{name}", report)
            elif schema.get("additionalProperties") is False:
                report.error(f"{where}: unknown field {name}")


def check_source(source: dict, index: ProjectIndex, where: str, report: Report) -> None:
    kind, ref = source["type"], source["ref"]
    if kind == "author" and not (index.root / DOCS_DIR / NOTES_NAME).is_file():
        report.error(f"{where}: an author source needs the answer written down in {DOCS_DIR}/{NOTES_NAME}")
    if kind in {"code", "env_example", "docs"}:
        name, _, line = ref.partition(":")
        if name.startswith(DOCS_DIR + "/"):
            if not (index.root / name).is_file():
                report.error(f"{where}: source does not exist: {ref}")
        elif not index.path_exists(name):
            report.error(f"{where}: source does not exist: {ref}")
        elif line and name in index.file_set:
            last = int(re.findall(r"\d+", line)[-1]) if re.search(r"\d", line) else 0
            if last > index.text(name).count("\n") + 1:
                report.error(f"{where}: line out of range: {ref}")
    elif kind == "git" and re.fullmatch(r"[0-9a-f]{7,40}", ref) and run_git(index.root, "cat-file", "-e", ref) is None:
        report.error(f"{where}: unknown commit: {ref}")


def normal(command: str) -> str:
    return re.sub(r"\s+", " ", command).strip()


def accepted_commands(facts: dict, index: ProjectIndex, report: Report) -> set[str]:
    """Commands that were executed, or that the static check gets wrong and the facts vouch for with evidence."""
    accepted = {normal(c["command"]) for c in facts.get("commands", [])
                if any(s["type"] == "executed" for s in c["sources"])}
    for i, item in enumerate(facts.get("overrides", [])):
        check_source({"type": "code", "ref": item["evidence"]}, index, f"overrides[{i}]", report)
        accepted.add(normal(item["command"]))
    return accepted


def is_accepted(command: str, accepted: set[str]) -> bool:
    command = normal(command)
    return any(command == a or command.startswith(a + " ") for a in accepted)


def validate_facts(path: Path, index: ProjectIndex, report: Report) -> None:
    raw = path.read_text(encoding="utf-8")
    try:
        facts = json.loads(raw)
    except ValueError as error:
        report.error(f"facts: invalid JSON: {error}")
        return
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    check_schema(facts, schema, schema, "facts", report)
    if report.errors:
        return
    check_secrets(raw, "facts", report)
    for group in ("facts", "commands", "problems", "decisions"):
        for i, item in enumerate(facts[group]):
            where = f"{group}[{i}]"
            for source in item["sources"] + item.get("reason_sources", []):
                check_source(source, index, where, report)
            kinds = {s["type"] for s in item["sources"]}
            confirmed = item.get("status") == "confirmed" or item.get("state") == "current"
            if confirmed and not kinds & HARD_SOURCES:
                report.error(f"{where}: confirmed without a code, git, executed or author source (has {sorted(kinds)})")
    accepted = accepted_commands(facts, index, report)
    for i, item in enumerate(facts["commands"]):
        for status, message in index.check_command(item["command"]):
            if status == "missing" and is_accepted(item["command"], accepted):
                report.warn(f"commands[{i}]: accepted without a static check: {item['command']}")
            elif status == "missing":
                report.error(f"commands[{i}]: {item['command']}: {message}")
    for i, item in enumerate(facts["decisions"]):
        if item["state"] == "abandoned" and not item.get("keywords"):
            report.error(f"decisions[{i}]: abandoned decision needs keywords, so the guide can be checked for them")
    variables = index.env_report()["variables"]
    listed = {e["name"] for e in facts["env"]}
    expected = {n for n, v in variables.items() if not v["tests_only"] and v["certain"]}
    for name in sorted(expected - listed):
        report.error(f"env: missing variable {name}")
    for name in sorted({n for n, v in variables.items() if not v["certain"]} - listed):
        report.warn(f"env: {name} looks like a variable read through a schema; confirm it in the code")
    for name in sorted(listed - set(variables)):
        report.error(f"env: {name} not found in code or examples")
    for item in facts["env"]:
        declared = bool(variables.get(item["name"], {}).get("declared_in"))
        if item["name"] in variables and item["in_example"] != declared:
            report.error(f"env: {item['name']}: in_example should be {str(declared).lower()}")


# --- guide ----------------------------------------------------------------


def check_secrets(text: str, where: str, report: Report) -> None:
    for start, _, kind in secret_spans(text):
        report.error(f"{where}:{text.count(chr(10), 0, start) + 1}: possible secret ({kind})")


def strip_code(text: str) -> str:
    text = re.sub(r"^```.*?^```[ \t]*$", " ", text, flags=re.S | re.M)
    return re.sub(r"`[^`\n]+`", " ", text)


def slug(title: str) -> str:
    title = re.sub(r"[`*_]", "", title).strip().lower()
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", title))


def check_paths(text: str, index: ProjectIndex, where, report: Report) -> None:
    basenames = {Path(f).name for f in index.files}
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if re.match(r"^\s*(```|~~~)", line):
            fenced = not fenced
            continue
        if fenced:
            continue
        for code in re.findall(r"(?<!`)`([^`\n]+)`(?!`)", line):
            call = re.fullmatch(r"([\w.]+)\(\)", code)
            if call:
                if not re.search(rf"\b{re.escape(call[1].split('.')[-1])}\b", index.code_blob):
                    report.error(f"{where(number)}: function not found in code: {code}")
                continue
            match = re.fullmatch(r"([\w.@~*<>\[\]()\\/-]+?)(?::(\d+)(?:-(\d+))?)?", code)
            if not match or code.startswith("/") or code.startswith("~"):
                continue
            path = match[1].replace("\\", "/")
            suffix = Path(path).suffix.lower()
            special = Path(path).name in {"Makefile", "Dockerfile"} or path.startswith(".env")
            looks_like_path = "/" in path or suffix in TEXT_EXTENSIONS or special
            if not looks_like_path or re.search(r"\.(?:com|io|org|dev|net|pl)\b", path.split("/")[0]):
                continue
            if "<" in path or "*" in path:
                parent = re.split(r"[^/]*[<*]", path)[0].rstrip("/")
                if parent and not index.path_exists(parent):
                    report.error(f"{where(number)}: directory does not exist: {parent}")
                continue
            if index.path_exists(path) or path.startswith(DOCS_DIR):
                last = int(match[3] or match[2] or 0)
                if path in index.file_set and last > index.text(path).count("\n") + 1:
                    report.error(f"{where(number)}: line out of range: {code}")
            elif is_secret_path(path):
                continue
            elif "/" not in path and path in basenames:
                continue
            elif path.split("/")[0] in index.dirs or suffix in CODE_EXTENSIONS or path.endswith("/") or "/" not in path:
                note = report.warn if "[gaps" in where(number) else report.error
                note(f"{where(number)}: path does not exist: {path}")
            else:
                report.warn(f"{where(number)}: not checked: {code}")


def check_commands(text: str, index: ProjectIndex, accepted: set[str], where, report: Report) -> None:
    documents = "\n".join(index.text(f) for f in index.files if f.lower().endswith((".md", ".mdx")))
    for number, command, cwd in iter_commands(text):
        if "[gaps" in where(number) and (command in documents or is_accepted(command, accepted)):
            continue  # quoting a stale command from the project documents, or disclosing an accepted one
        for status, message in index.check_command(command, cwd):
            if status == "missing" and is_accepted(command, accepted):
                report.warn(f"{where(number)}: accepted without a static check: {command}")
            elif status == "missing":
                report.error(f"{where(number)}: {command}: {message}")
            elif status == "unverified":
                report.warn(f"{where(number)}: {message}")
    for number, line in enumerate(text.splitlines(), 1):
        for url in re.finditer(r"https?://(?:localhost|127\.0\.0\.1):(\d+)(/[\w/.-]*)?", line):
            if not re.search(rf"\b{url[1]}\b", index.code_blob):
                report.warn(f"{where(number)}: port {url[1]} not found in the project")
            static = [p for p in (url[2] or "").split("/") if p and not p.isdigit()]
            if static and static[-1] not in index.code_blob:
                report.warn(f"{where(number)}: route {url[2]} not found in the project")


def check_env(sections: dict[str, str], index: ProjectIndex, text: str, where, report: Report) -> None:
    env = index.env_report()
    expected = [n for n, v in env["variables"].items() if v["used_in"] and not v["tests_only"] and v["certain"]]
    if expected and "env" not in sections:
        report.error("section env is missing, but the project uses environment variables")
        return
    _, header, rows, _ = split_env_table(sections.get("env", ""))
    if expected and (not header or len(cells(header[0])) != 6):
        report.error("env: the table must have 6 columns: name, purpose, required, format, used in, where to get it")
    for name in expected:
        if name not in rows:
            report.error(f"env: {name} is used in code but missing from the table")
    for name in env["check_manually"]:
        if name not in rows:
            report.warn(f"env: {name} looks like a variable read through a schema; confirm it in the code and add it")
    for name, row in rows.items():
        for ref in re.findall(r"`([^`]+)`", row[4]) if name in env["variables"] and len(row) > 4 else []:
            file = ref.split(":")[0]
            if file in index.file_set and name.lower() not in index.text(file).lower():
                report.warn(f"env: {file} does not mention {name}; check the column with the place of use")
    differences = sections.get("env", "") + sections.get("gaps", "")
    outside_table = re.sub(r"^\|.*$", "", differences, flags=re.M)
    for name in env["missing_in_example"]:
        if name not in outside_table:
            report.error(f"env: report that {name} is missing from the env example")
    for name in env["unused_in_code"]:
        if name not in differences:
            report.error(f"env: report that {name} is declared but unused")
    constants = re.findall(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]+)\s*[:=]", index.code_blob, re.M)
    known = set(env["variables"]) | set(constants)
    for number, line in enumerate(text.splitlines(), 1):
        for name in re.findall(r"`([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)`", line):
            if name not in known and name not in index.code_blob:
                report.error(f"{where(number)}: unknown variable or constant: {name}")


def check_links(body: str, sections: list[tuple[str, str]], report: Report) -> None:
    """Links must use heading anchors, because only those work both on GitHub and in the PDF."""
    prose = re.sub(r"^```.*?^```[ \t]*$", "", body, flags=re.S | re.M)
    anchors: set[str] = set()
    for title in re.findall(r"^#{1,4}\s+(.+)$", prose, re.M):
        base = name = slug(title)
        n = 1
        while name in anchors:
            name, n = f"{base}-{n}", n + 1
        anchors.add(name)
    headings = {key: slug(text.splitlines()[0].lstrip("# ")) for key, text in sections if text.startswith("#")}
    for target in re.findall(r"\]\(#([^)]+)\)", prose):
        if target in anchors:
            continue
        if target in headings:
            report.error(f"link #{target} works only in the PDF; use the heading anchor #{headings[target]}")
        else:
            report.error(f"broken internal link: #{target}")


def check_requirements(text: str, sections: dict[str, str], report: Report) -> None:
    """Every tool the reader has to run should be listed among the requirements."""
    listed = sections.get("requirements")
    if listed is None:
        return
    used = set()
    for _, command, _ in iter_commands(text):
        used |= set(re.findall(r"(?:^|[|;&(]\s*)([\w.-]+)", command)) & EXTERNAL_TOOLS
    prose = re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.S | re.M)
    used |= {code.split(" ")[0] for code in re.findall(r"(?<!`)`([^`\n]+ [^`\n]+)`(?!`)", prose)} & EXTERNAL_TOOLS
    for tool in sorted(used):
        if not re.search(rf"(?<![\w-]){re.escape(tool)}(?![\w-])", listed, re.I):
            report.warn(f"requirements: {tool} is used in commands but not listed in this section")


def check_quotes(body: str, workspace: Path | None, report: Report) -> None:
    folder = (workspace or Path("/nonexistent")) / "sessions"
    if not folder.is_dir():
        return

    def words(text: str) -> list[str]:
        return re.findall(r"\w+", strip_code(text).lower())

    known = set()
    for file in folder.glob("*.md"):
        tokens = words(file.read_text(encoding="utf-8"))
        known |= {tuple(tokens[i : i + QUOTE_WORDS]) for i in range(len(tokens) - QUOTE_WORDS + 1)}
    tokens = words(body)
    for i in range(len(tokens) - QUOTE_WORDS + 1):
        if tuple(tokens[i : i + QUOTE_WORDS]) in known:
            report.error(f"copied from a session, rephrase: \"{' '.join(tokens[i:i + QUOTE_WORDS])}\"")
            return


def check_people(text: str, project: Path, author: str, report: Report) -> None:
    names = {n.strip() for n in (run_git(project, "log", "--format=%an%n%cn") or "").splitlines()}
    for name in names:
        if len(name) > 4 and " " in name and name.lower() != author.lower() and name.lower() in text.lower():
            report.error("the guide names another person from git history")


def check_facts_used(facts: dict, sections: dict[str, str], report: Report) -> None:
    if not facts:
        return
    for item in facts.get("overrides", []):
        if item["command"] not in sections.get("gaps", ""):
            report.error(f"gaps: say that this command was not confirmed automatically: {item['command']}")
    from_author = [f for f in facts.get("facts", []) if {s["type"] for s in f["sources"]} == {"author"}]
    if from_author and "według autora" not in "\n".join(sections.values()).lower():
        report.warn("facts known only from the author are not marked; start such a sentence with 'Według autora projektu'")
    for decision in facts.get("decisions", []):
        if decision["state"] == "abandoned":
            for keyword in decision.get("keywords", []):
                for key, text in sections.items():
                    if key not in {"decisions", "gaps", "env"} and keyword.lower() in text.lower():
                        report.error(f"{key}: abandoned idea described outside decisions: {keyword}")
    groups = [facts.get(g, []) for g in ("facts", "commands", "problems")]
    unconfirmed = sum(i.get("status") == "unconfirmed" for g in groups for i in g) + len(facts.get("gaps", []))
    entries = len(re.findall(r"^\s*(?:[-*]|\d+\.)\s|^\|", sections.get("gaps", ""), re.M))
    if unconfirmed and not entries:
        report.error(f"gaps: {unconfirmed} unconfirmed facts or gaps, but the section lists none")


def check_blocks(text: str, where, report: Report) -> None:
    language = None
    for number, line in enumerate(text.splitlines(), 1):
        fence = re.match(r"^\s*```\s*([\w+-]*)", line)
        if fence:
            if language is None and not fence[1]:
                report.warn(f"{where(number)}: code block without a language")
            language = (fence[1] or "text") if language is None else None
        elif language in SHELL_LANGUAGES and len(line) > 100:
            report.warn(f"{where(number)}: command longer than 100 characters, it will wrap in the PDF")
        if re.search(r"\{\{|\bTODO\b|\bTBD\b|<!-- (?!section:)", line):
            report.error(f"{where(number)}: leftover template text")
        if language is None and "—" in line:
            report.warn(f"{where(number)}: long dash, use a comma or colon")
        if "[gaps" in where(number) and re.search(r"\b(?:zapytaj|dopytaj|skontaktuj|ustal\w*)\b", line, re.I):
            report.warn(f"{where(number)}: the reader cannot ask anyone; ask the author now or state what is unknown")
    if language is not None:
        report.error("unclosed code block")


def validate_guide(path: Path, index: ProjectIndex, facts: Path | None, workspace: Path | None, report: Report) -> None:
    text = read_guide(path)
    meta, body = split_frontmatter(text)
    _, section_list = split_sections(body)
    sections = dict(section_list)

    lock_path = path.with_name(".guide-lock.json")
    lock = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.exists() else {}
    edited = {k for k, v in section_list if lock and digest(v) != lock.get("sections", {}).get(k)}
    line_section, current = {}, "metadata"
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r"<!-- section:([\w-]+) -->", line)
        current = marker[1] if marker else current
        line_section[number] = current

    def where(number: int) -> str:
        section = line_section.get(number, "?")
        return f"line {number} [{section}{', edited by hand' if section in edited else ''}]"

    for key in REQUIRED_META:
        if not meta.get(key):
            report.error(f"metadata: missing {key}")
    for key in REQUIRED_SECTIONS:
        if key not in sections:
            report.error(f"missing section: {key}")
    if len(sections) != len(section_list):
        report.error("duplicate section markers")
    for key in set(sections) - KNOWN_SECTIONS:
        report.warn(f"custom section: {key}")
    for key, content in section_list:
        if not re.match(r"##\s+\S", content):
            report.error(f"{key}: section must start with a level 2 heading")

    facts_data = json.loads(facts.read_text(encoding="utf-8")) if facts else {}
    notes = index.root / DOCS_DIR / NOTES_NAME
    if notes.is_file():
        check_secrets(read_guide(notes), NOTES_NAME, report)
    repo = meta.get("repo", "")
    for address in re.findall(r"git clone\s+([^\s<]\S*)", sections.get("quickstart", "")):
        if is_repo_address(repo) and address != repo:
            report.warn(f"quickstart: git clone uses {address}, but the metadata says {repo}")

    check_secrets(text, "guide", report)
    check_paths(text, index, where, report)
    check_commands(text, index, accepted_commands(facts_data, index, report), where, report)
    check_env(sections, index, text, where, report)
    check_links(body, section_list, report)
    check_requirements(text, sections, report)
    check_quotes(body, workspace, report)
    check_people(body, index.root, meta.get("author", ""), report)
    check_facts_used(facts_data, sections, report)
    check_blocks(text, where, report)
    report.notes.append(f"left for the author to fill in ({PLACEHOLDER}): {text.count(PLACEHOLDER)}")
    if edited:
        report.notes.append(f"sections edited by hand: {sorted(edited)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["facts", "guide"])
    parser.add_argument("file")
    parser.add_argument("--project", default=".")
    parser.add_argument("--facts", help="facts file, enables checks of abandoned ideas and gaps")
    parser.add_argument("--workspace", help="workspace, enables the check for session quotes")
    parser.add_argument("--json", help="write the report to this file")
    args = parser.parse_args()

    index = ProjectIndex(project_root(args.project))
    report = Report()
    if args.what == "facts":
        validate_facts(Path(args.file), index, report)
    else:
        facts = Path(args.facts) if args.facts else None
        workspace = Path(args.workspace) if args.workspace else None
        validate_guide(Path(args.file), index, facts, workspace, report)
    if args.json:
        write_json(Path(args.json), {"errors": report.errors, "warnings": report.warnings, "notes": report.notes})
    for message in report.errors:
        print(f"ERROR   {message}")
    for message in report.warnings:
        print(f"warning {message}")
    for message in report.notes:
        print(f"note    {message}")
    print(f"{args.what}: {len(report.errors)} error(s), {len(report.warnings)} warning(s)")
    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
