"""Build project-docs.skill for claude.ai.

claude.ai accepts only a few frontmatter keys, so the packaged SKILL.md loses `hooks`, `argument-hint` and
`disable-model-invocation`. All other files are identical to the repository.
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / "project-docs"
ALLOWED_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}


def packaged_skill_md(text: str) -> str:
    _, frontmatter, body = text.split("---\n", 2)
    blocks = re.findall(r"^([\w-]+):(.*\n(?:[ \t]+.*\n)*)", frontmatter, re.M)
    kept = "".join(f"{key}:{value}" for key, value in blocks if key in ALLOWED_KEYS)
    return f"---\n{kept}---\n{body}"


def build(output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SKILL.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            name = path.relative_to(REPO).as_posix()
            if path == SKILL / "SKILL.md":
                archive.writestr(name, packaged_skill_md(path.read_text(encoding="utf-8")))
            else:
                archive.write(path, name)
    return output


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "dist" / "project-docs.skill"))
