"""Create and remove the temporary workspace; report changes made to the project meanwhile."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from common import DOCS_DIR, GUIDE_NAME, project_root, run_git, write_json

MARKER = ".project-docs-workspace.json"


def snapshot(project: Path) -> dict[str, str]:
    """Changed and untracked files with a content fingerprint."""
    status = run_git(project, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames")
    state = {"HEAD": (run_git(project, "rev-parse", "HEAD") or "").strip()}
    for row in (status or "").split("\0"):
        name = row[3:]
        if name and not name.startswith(DOCS_DIR + "/"):
            file = project / name
            digest = hashlib.sha256(file.read_bytes()).hexdigest()[:16] if file.is_file() else "deleted"
            state[name] = digest
    return state


def create(args: argparse.Namespace) -> int:
    project = project_root(args.project)
    base = Path(args.base).expanduser().resolve() if args.base else None
    if base and (base == project or project in base.parents):
        print("refusing: the workspace must be outside the project")
        return 1
    if base:
        base.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix="project-docs-", dir=base))
    guide = project / DOCS_DIR / f"{GUIDE_NAME}.md"
    copied = guide.is_file() and not args.fresh
    if copied:
        shutil.copyfile(guide, path / f"{GUIDE_NAME}.md")
    write_json(path / MARKER, {"project": str(project), "state": snapshot(project), "copied_guide": copied})
    print(path.as_posix())
    print(f"existing guide copied to {GUIDE_NAME}.md in the workspace: update that copy" if copied
          else "no guide copied: start from the template")
    return 0


def clean(args: argparse.Namespace) -> int:
    path = Path(args.path).resolve()
    marker = path / MARKER
    if not path.name.startswith("project-docs-") or not marker.is_file():
        print("refusing to delete: not a project-docs workspace")
        return 1
    data = json.loads(marker.read_text(encoding="utf-8"))
    before, after = data["state"], snapshot(Path(data["project"]))
    changed = sorted(n for n in set(before) | set(after) if before.get(n) != after.get(n))
    shutil.rmtree(path)
    print("workspace removed")
    if changed:
        print(f"WARNING: project files changed outside {DOCS_DIR}: {', '.join(changed)}")
        return 1
    print(f"project unchanged outside {DOCS_DIR}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    creating = commands.add_parser("create")
    creating.add_argument("--project", default=".")
    creating.add_argument("--base", help="parent folder for the workspace, e.g. the session scratchpad")
    creating.add_argument("--fresh", action="store_true", help="do not copy the existing guide")
    creating.set_defaults(run=create)
    cleaning = commands.add_parser("clean")
    cleaning.add_argument("path")
    cleaning.set_defaults(run=clean)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
