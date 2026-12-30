"""Merge a newly written guide into the existing one and keep manual edits.

The lock file stores hashes of the text the skill wrote. A section, env table cell or metadata field whose
current hash differs from the lock was edited by hand. It wins over the new version until it is reset, and the
lock keeps the old hash, so the edit stays recognised on every later run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from common import (
    PLACEHOLDER, apply_repo, join_frontmatter, read_guide, split_frontmatter, split_sections, write_json, write_text,
)

ALWAYS_REFRESH = {"date", "commit"}
MANUAL = "manual"
ROW = re.compile(r"^\|(.+)\|\s*$")


def digest(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n")).strip()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def cells(row: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def split_env_table(section: str) -> tuple[list[str], list[str], dict[str, list[str]], list[str]]:
    """Return (text before, header rows, {variable: cells}, text after) for the first table."""
    lines = section.split("\n")
    start = next((i for i, line in enumerate(lines) if ROW.match(line)), None)
    if start is None:
        return lines, [], {}, []
    end = start
    while end < len(lines) and ROW.match(lines[end]):
        end += 1
    rows = {re.sub(r"[`*]", "", cells(line)[0]): cells(line) for line in lines[start + 2 : end]}
    return lines[:start], lines[start : start + 2], rows, lines[end:]


def env_hashes(section: str) -> dict:
    before, header, rows, after = split_env_table(section)
    return {
        "text": digest("\n".join(before + header + after)),
        "rows": {name: [digest(c) for c in row] for name, row in rows.items()},
    }


def merge_env(old: str, new: str, lock: dict, reset: bool, report: dict) -> tuple[str, dict]:
    """Merge the env section cell by cell. Returns (text, lock)."""
    old_before, old_header, old_rows, old_after = split_env_table(old)
    new_before, new_header, new_rows, new_after = split_env_table(new)
    new_lock = env_hashes(new)
    same_shape = old_rows and new_rows and len(cells(old_header[0])) == len(cells(new_header[0]))
    if not same_shape:
        if reset or digest(old) == digest(new):
            return new, new_lock
        report["manual"].append("env (cała sekcja, tabela ma inny układ)")
        return old, lock or {"text": MANUAL, "rows": {}}

    before, header, after = new_before, new_header, new_after
    if not reset and digest("\n".join(old_before + old_header + old_after)) != lock.get("text"):
        before, header, after = old_before, old_header, old_after
        new_lock["text"] = lock.get("text", MANUAL)
        if digest("\n".join(before + header + after)) != digest("\n".join(new_before + new_header + new_after)):
            report["manual"].append("env: tekst obok tabeli")

    locked_rows = lock.get("rows", {})
    rows = []
    for name, row in new_rows.items():
        locked = locked_rows.get(name)
        if name not in old_rows:
            if locked and not reset:
                report["manual"].append(f"env: {name} usunięta ręcznie")
                new_lock["rows"][name] = locked
                continue
            rows.append(row)
            continue
        merged, hashes = [], []
        for i, cell in enumerate(row):
            current = old_rows[name][i] if i < len(old_rows[name]) else cell
            base = locked[i] if locked and i < len(locked) else None
            manual = not reset and (digest(current) != base if base else current != cell)
            if cell == PLACEHOLDER and current != PLACEHOLDER:
                manual = True  # a value typed by the author is never replaced by the placeholder
            merged.append(current if manual else cell)
            hashes.append((base or MANUAL) if manual else digest(cell))
            if manual and digest(current) != digest(cell) and cell != PLACEHOLDER:
                report["manual"].append(f"env: {name}, kolumna {i + 1}")
        rows.append(merged)
        new_lock["rows"][name] = hashes
    for name, row in old_rows.items():
        locked = locked_rows.get(name)
        if name not in new_rows and not reset and (locked is None or [digest(c) for c in row] != locked):
            rows.append(row)
            new_lock["rows"][name] = locked or [MANUAL] * len(row)
            report["manual"].append(f"env: {name} (nie ma jej już w kodzie)")
    return "\n".join(before + header + ["| " + " | ".join(r) + " |" for r in rows] + after), new_lock


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new", required=True, help="guide written in the workspace")
    parser.add_argument("--target", required=True, help="guide in the project")
    parser.add_argument("--report", help="JSON report path")
    parser.add_argument("--reset", default="", help="sections to overwrite with the new text: ids separated by commas, or all")
    args = parser.parse_args()

    target = Path(args.target)
    lock_path = target.with_name(".guide-lock.json")
    new_meta, new_body = split_frontmatter(read_guide(Path(args.new)))
    preamble, new_sections = split_sections(new_body)
    reset = {name for name in re.split(r"[,\s]+", args.reset) if name}
    report: dict = {"manual": [], "proposals": [], "removed_by_user": [], "reset": [], "unknown_reset": []}

    old_meta, old_sections, lock = {}, [], {}
    if target.exists():
        lock = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.exists() else {}
        old_meta, old_body = split_frontmatter(read_guide(target))
        _, old_sections = split_sections(old_body)
    old, locked = dict(old_sections), lock.get("sections", {})
    report["unknown_reset"] = sorted(reset - {"all"} - {key for key, _ in new_sections})

    meta_lock = {key: digest(value) for key, value in new_meta.items()}
    for key, value in old_meta.items():
        if key in ALWAYS_REFRESH:
            continue
        base = lock.get("meta", {}).get(key)
        manual = digest(value) != base if base else value != new_meta.get(key, value)
        if value != PLACEHOLDER and new_meta.get(key) == PLACEHOLDER:
            manual = True
        if manual:
            if value != new_meta.get(key) != PLACEHOLDER:
                report["manual"].append(f"metadane: {key}")
            new_meta[key] = value
            meta_lock[key] = base or MANUAL
    new_sections = [(key, apply_repo(new_meta.get("repo", ""), text)) for key, text in new_sections]

    section_lock, env_lock, merged = {}, {}, []
    for key, text in new_sections:
        overwrite = "all" in reset or key in reset
        section_lock[key] = digest(text)
        if key == "env":
            if key in old:
                text, env_lock = merge_env(old[key], text, lock.get("env", {}), overwrite, report)
            elif key in locked and not overwrite:
                report["removed_by_user"].append(key)
                continue
            else:
                env_lock = env_hashes(text)
        elif overwrite:
            if key in old and digest(old[key]) != digest(text):
                report["reset"].append(key)
        elif key not in old:
            if key in locked:
                report["removed_by_user"].append(key)
                continue
        elif digest(old[key]) != locked.get(key):
            if digest(old[key]) != digest(text):
                proposal = Path(args.new).parent / "proposals" / f"{key}.md"
                write_text(proposal, text + "\n")
                report["proposals"].append({"section": key, "file": str(proposal)})
            report["manual"].append(key)
            section_lock[key] = locked.get(key, MANUAL)
            text = old[key]
        merged.append((key, text))

    known = {key for key, _ in new_sections}
    for position, (key, text) in enumerate(old_sections):
        if key in known or digest(text) == locked.get(key) or "all" in reset:
            continue
        previous = [k for k, _ in old_sections[:position]]
        index = max((i + 1 for i, (k, _) in enumerate(merged) if k in previous), default=len(merged))
        merged.insert(index, (key, text))
        section_lock[key] = locked.get(key, MANUAL)
        report["manual"].append(f"{key} (sekcja dodana lub zmieniona ręcznie)")

    body = preamble.strip() + "\n\n" if preamble.strip() else ""
    body += "\n\n".join(f"<!-- section:{key} -->\n{text}" for key, text in merged) + "\n"
    document = join_frontmatter(new_meta, body)
    report["to_fill_in"] = document.count(PLACEHOLDER)
    write_text(target, document)
    write_json(lock_path, {"meta": meta_lock, "sections": section_lock, "env": env_lock})
    if args.report:
        write_json(Path(args.report), report)

    print(f"written: {target}")
    print(f"hand-edited parts kept: {report['manual'] or 'none'}")
    if report["proposals"]:
        print(f"the code changed in hand-edited sections, show these versions to the user: "
              f"{[p['file'] for p in report['proposals']]}")
    if report["removed_by_user"]:
        print(f"sections removed by the user, not restored: {report['removed_by_user']}")
    if report["reset"]:
        print(f"sections overwritten on request: {report['reset']}")
    if report["unknown_reset"]:
        print(f"WARNING: unknown section ids in --reset: {report['unknown_reset']}")
    print(f"places left for the author to fill in ({PLACEHOLDER}): {report['to_fill_in']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
