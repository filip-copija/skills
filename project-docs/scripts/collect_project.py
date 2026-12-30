"""Collect structure, manifests, commands and env variables into project.json."""
from __future__ import annotations

import argparse
import re
from collections import Counter
from datetime import date
from pathlib import Path

from common import (
    CODE_EXTENSIONS, DOCS_DIR, GUIDE_NAME, NOTES_NAME, PLACEHOLDER, is_secret_path, mask, project_root, read_guide,
    run_git, split_frontmatter, write_json,
)
from project_index import ProjectIndex, iter_commands

MANIFESTS = {
    "package.json", "pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.py", "Pipfile", "go.mod",
    "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "Gemfile", "composer.json", "mix.exs", "deno.json",
    "Makefile", "justfile", "Justfile", "Taskfile.yml", "Dockerfile", "alembic.ini", "schema.prisma", "dbt_project.yml",
    "tsconfig.json", "pytest.ini", "tox.ini", "databricks.yml", "Chart.yaml", "main.tf", "vite.config.ts", "next.config.js",
    "pnpm-workspace.yaml", "turbo.json", "nx.json", "appsettings.json", "host.json", "global.json",
}
LOCKFILES = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "uv.lock", "poetry.lock", "Pipfile.lock",
             "go.sum", "Cargo.lock", "Gemfile.lock", "composer.lock", "packages.lock.json"}
ENTRYPOINTS = re.compile(r"(^|/)(main|app|server|index|manage|cli|__main__|program|application)\.\w+$", re.I)


def folder_tree(files: list[str], depth: int = 3) -> list[dict]:
    counts: Counter[str] = Counter()
    kinds: dict[str, Counter] = {}
    for name in files:
        parents = Path(name).parent.parts
        for i in range(1, min(len(parents), depth) + 1):
            folder = "/".join(parents[:i])
            counts[folder] += 1
            kinds.setdefault(folder, Counter())[Path(name).suffix or Path(name).name] += 1
    return [{"path": f + "/", "files": counts[f], "types": dict(kinds[f].most_common(4))} for f in sorted(counts)]


def git_info(project: Path) -> dict:
    def line(*args: str) -> str:
        return (run_git(project, *args) or "").strip()

    log = [mask(row, strict=True)[0] for row in line("log", "-40", "--date=short", "--pretty=%h %ad %s").splitlines()]
    changed = [row[3:] for row in line("status", "--porcelain").splitlines() if not row[3:].startswith(DOCS_DIR + "/")]
    return {
        "author": line("config", "user.name"),
        "commit": line("rev-parse", "--short", "HEAD"),
        "branch": line("branch", "--show-current"),
        "uncommitted_changes": bool(changed),
        "uncommitted_files": changed[:50],
        "tags": line("tag", "--sort=-creatordate").splitlines()[:10],
        "log": log,
    }


def existing_guide(project: Path) -> dict | None:
    """The guide from the previous run and what changed in the repository since then."""
    path = project / DOCS_DIR / f"{GUIDE_NAME}.md"
    if not path.is_file():
        return None
    text = read_guide(path)
    meta, _ = split_frontmatter(text)
    commit = (meta.get("commit") or "").split(" ")[0]
    info = {"path": f"{DOCS_DIR}/{GUIDE_NAME}.md", "date": meta.get("date"), "commit": commit,
            "to_fill_in": text.count(PLACEHOLDER), "changes_since": None}
    if re.fullmatch(r"[0-9a-f]{7,40}", commit) and run_git(project, "cat-file", "-e", commit + "^{commit}") is not None:
        log = run_git(project, "log", "--date=short", "--pretty=%h %ad %s", f"{commit}..HEAD") or ""
        files = run_git(project, "diff", "--name-only", f"{commit}..HEAD") or ""
        info["changes_since"] = {
            "commits": [mask(row, strict=True)[0] for row in log.splitlines()][:40],
            "files": [n for n in files.splitlines() if n and not n.startswith(DOCS_DIR + "/")][:200],
        }
    return info


def check_documents(index: ProjectIndex) -> list[dict]:
    """Commands from README and docs that do not match the code."""
    stale = []
    for name in index.files:
        if not name.lower().endswith((".md", ".mdx")):
            continue
        for number, command, cwd in iter_commands(index.text(name)):
            for status, message in index.check_command(command, cwd):
                if status != "ok":
                    stale.append({"source": f"{name}:{number}", "command": mask(command)[0], "status": status,
                                  "problem": message})
    return stale


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--out", required=True, help="workspace directory")
    args = parser.parse_args()

    project = project_root(args.project)
    index = ProjectIndex(project)
    names = [(f, Path(f).name) for f in index.files]
    ignored = [p.name for p in project.iterdir() if p.is_file() and is_secret_path(p.name)]
    secret_files = sorted(set(index.secret_files + ignored))
    notes = project / DOCS_DIR / NOTES_NAME
    data = {
        "name": project.name,
        "root": str(project),
        "date": date.today().isoformat(),
        "git": git_info(project),
        "existing_guide": existing_guide(project),
        "author_notes": f"{DOCS_DIR}/{NOTES_NAME}" if notes.is_file() else None,
        "file_count": len(index.files),
        "languages": dict(Counter(Path(f).suffix for f in index.files if Path(f).suffix in CODE_EXTENSIONS).most_common(8)),
        "folders": folder_tree(index.files),
        "files": index.files if len(index.files) <= 400 else index.files[:400] + [f"... {len(index.files) - 400} more"],
        "secret_files_not_read": secret_files,
        "manifests": [f for f, n in names if n in MANIFESTS or n.startswith("Dockerfile") or n.endswith((".csproj", ".sln"))],
        "lockfiles": [f for f, n in names if n in LOCKFILES],
        "documents": [f for f, n in names if n.lower().endswith((".md", ".mdx", ".rst", ".adoc"))],
        "ci_files": [f for f, n in names if f.startswith(".github/workflows/") or n in {".gitlab-ci.yml", "azure-pipelines.yml", "Jenkinsfile"}],
        "ci_secrets": index.ci_secrets,
        "migrations": [f for f, _ in names if re.search(r"(^|/)(migrations?|alembic/versions)/", f)],
        "tests": [f for f, _ in names if re.search(r"(^|/)(tests?|__tests__|spec)/|(\.|_)(test|spec)\.\w+$|(^|/)test_\w+\.py$", f)],
        "entrypoint_candidates": [f for f, _ in names if ENTRYPOINTS.search(f)],
        "commands": {
            "make": index.make_targets,
            "package_scripts": index.package_scripts,
            "task_runners": index.task_targets,
            "python_scripts": index.python_scripts,
            "ci": index.ci_commands,
        },
        "compose": index.compose,
        "env": index.env_report(),
        "stale_document_commands": check_documents(index),
    }
    out = Path(args.out) / "project.json"
    write_json(out, data)
    env, guide = data["env"], data["existing_guide"]
    print(f"project: {data['name']} ({data['file_count']} files) -> {out}")
    print(f"env variables: {len(env['variables'])}, missing in example: {env['missing_in_example'] or 'none'}, "
          f"declared but unused: {env['unused_in_code'] or 'none'}, check manually: {env['check_manually'] or 'none'}")
    print(f"stale commands in documents: {len(data['stale_document_commands'])}")
    print(f"secret files skipped: {secret_files or 'none'}")
    if guide:
        changes = guide["changes_since"]
        since = f"{len(changes['commits'])} commit(s), {len(changes['files'])} file(s) changed" if changes else "unknown"
        print(f"existing guide: commit {guide['commit'] or '?'} from {guide['date']}; since then: {since}")
    print(f"author notes: {data['author_notes'] or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
