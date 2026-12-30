"""Extract masked user/assistant text from Claude Code sessions and auto memory."""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from common import mask, project_root, run_git, write_json, write_text
from project_index import ProjectIndex

# Entry types that never carry conversation text. Anything else unknown is counted and reported.
SILENT_TYPES = {
    "attachment", "system", "summary", "progress", "queue-operation", "last-prompt", "file-history-snapshot",
    "tools-used", "cost-state", "api-request-route", "atis-latch", "custom-title", "ai-title", "agent-name", "tag",
    "mode", "permission-mode", "pr-link", "worktree-state", "content-replacement",
}
NOISE_BLOCKS = re.compile(
    r"<(system-reminder|command-name|command-message|command-args|local-command-stdout|local-command-stderr"
    r"|local-command-caveat|task-notification|bash-input|bash-stdout|bash-stderr|ide_[\w-]+)>.*?</\1>", re.S)
MESSAGE_LIMIT = 6000
PROGRESS_NOTE_LIMIT = 300  # shorter assistant texts between tool calls only narrate the work


def config_dir(override: str | None) -> Path:
    return Path(override or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()


def project_roots(project: Path) -> list[Path]:
    """The project and every git worktree of the same repository."""
    listed = run_git(project, "worktree", "list", "--porcelain") or ""
    roots = [project] + [Path(m) for m in re.findall(r"^worktree (.+)$", listed, re.M)]
    unique: dict[str, Path] = {}
    for root in roots:
        unique.setdefault(normalise(root), root)
    return list(unique.values())


def normalise(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(str(path))).replace("\\", "/").rstrip("/")


def encoded_name(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))[:200]


def belongs(cwd: str, roots: list[str]) -> bool:
    current = normalise(cwd)
    return any(current == root or current.startswith(root + "/") for root in roots)


def read_entries(path: Path):
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.strip():
                try:
                    entry = json.loads(line)
                except ValueError:
                    entry = None
                yield entry if isinstance(entry, dict) else None


def session_cwd(path: Path) -> str | None:
    for i, entry in enumerate(read_entries(path)):
        if entry and isinstance(entry.get("cwd"), str):
            return entry["cwd"]
        if i > 200:
            break
    return None


def find_sessions(base: Path, roots: list[Path], excluded: set[str]) -> tuple[list[Path], list[Path]]:
    projects = base / "projects"
    if not projects.is_dir():
        return [], []
    known_names = {encoded_name(r)[:200] for r in roots}
    normal_roots = [normalise(r) for r in roots]
    sessions, folders = [], []
    for folder in sorted(p for p in projects.iterdir() if p.is_dir()):
        by_name = any(folder.name == n or (len(n) == 200 and folder.name.startswith(n)) for n in known_names)
        matched = by_name
        for file in sorted(folder.glob("*.jsonl")):
            if file.stem in excluded:
                continue
            cwd = session_cwd(file)
            if belongs(cwd, normal_roots) if cwd else by_name:
                sessions.append(file)
                matched = True
        if matched:
            folders.append(folder)
    return sessions, folders


def clean(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", NOISE_BLOCKS.sub("", text)).strip()


def message_text(entry: dict) -> str:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return clean(content)
    if isinstance(content, list):
        parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
        return clean("\n".join(p for p in parts if isinstance(p, str)))
    return ""


def parse_session(path: Path, seen: set[str], unknown: Counter) -> list[tuple[str, str, str]]:
    """Return (timestamp, role, raw text)."""
    messages = []
    for entry in read_entries(path):
        if entry is None:
            unknown["<invalid json>"] += 1
            continue
        kind = entry.get("type")
        if kind not in ("user", "assistant"):
            if kind not in SILENT_TYPES:
                unknown[str(kind)] += 1
            continue
        if entry.get("isMeta") or entry.get("isSidechain") or entry.get("isCompactSummary") or entry.get("isApiErrorMessage"):
            continue
        identifier = entry.get("uuid")
        if identifier in seen:
            continue
        if identifier:
            seen.add(identifier)
        text = message_text(entry)
        if text:
            messages.append((str(entry.get("timestamp") or ""), "U" if kind == "user" else "C", text))
    return messages


def parse_export(path: Path) -> list[tuple[str, str, str]]:
    """Plain-text /export: keep prompts and prose, drop tool calls and their output."""
    role, buffer, messages = None, [], []

    def flush() -> None:
        text = clean("\n".join(buffer))
        if role and text:
            messages.append(("", role, text))
        buffer.clear()

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        prompt = re.match(r"^\s{0,2}[>❯]\s+(.*)", line)
        bullet = re.match(r"^\s{0,2}[●⏺•]\s+(.*)", line)
        if prompt:
            flush()
            role = "U"
            buffer.append(prompt[1])
        elif bullet:
            flush()
            role = None if re.match(r"[\w.:-]+(?: [\w.:-]+)?\(.*", bullet[1]) else "C"
            buffer.append(bullet[1])
        elif re.match(r"^\s*[⎿└]", line):
            flush()
            role = None
        elif role:
            buffer.append(line.strip())
    flush()
    return messages


def drop_progress_notes(messages: list[tuple[str, str, str]]) -> tuple[list[tuple[str, str, str]], int]:
    """Keep user prompts, the last assistant text of every turn and longer explanations."""
    kept, turn, dropped = [], [], 0

    def close() -> None:
        nonlocal dropped
        for position, item in enumerate(turn):
            if position == len(turn) - 1 or len(item[2]) >= PROGRESS_NOTE_LIMIT:
                kept.append(item)
            else:
                dropped += 1
        turn.clear()

    for item in messages:
        if item[1] == "U":
            close()
            kept.append(item)
        else:
            turn.append(item)
    close()
    return kept, dropped


def other_people(project: Path) -> list[str]:
    own = {(run_git(project, "config", "user.name") or "").strip().lower()}
    names = {n.strip() for n in (run_git(project, "log", "--format=%an%n%cn") or "").splitlines()}
    names = {n for n in names if len(n) > 3 and n.lower() not in own and n != "GitHub" and "[bot]" not in n}
    parts = {p for n in names if " " in n for p in n.split() if len(p) > 3}
    own_parts = {p for n in own for p in n.split()}
    return sorted(names | {p for p in parts if p.lower() not in own_parts}, key=len, reverse=True)


def known_names(project: Path) -> frozenset[str]:
    """Paths and identifiers with digits that already exist in the repository, so they are not secrets."""
    index = ProjectIndex(project)
    words = set(re.findall(r"[A-Za-z_][\w./\-]{6,}", index.code_blob)) | set(index.files)
    words |= {Path(f).name for f in index.files}
    return frozenset(w.rstrip(".:,") for w in words if any(c.isdigit() for c in w))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--out", required=True, help="workspace directory")
    parser.add_argument("--config-dir", help="defaults to CLAUDE_CONFIG_DIR or ~/.claude")
    parser.add_argument("--exports", help="folder with /export text files, used instead of JSONL")
    parser.add_argument("--exclude-session", action="append", default=[])
    parser.add_argument("--max-chars", type=int, default=400_000,
                        help="read the newest sessions up to this many characters; 0 reads the whole history")
    parser.add_argument("--chunk-size", type=int, default=100_000)
    args = parser.parse_args()

    project = project_root(args.project)
    base = config_dir(args.config_dir)
    unknown: Counter[str] = Counter()
    masked = dropped = 0
    known = known_names(project)
    people = other_people(project)
    people_pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, people)) + r")\w{0,3}\b") if people else None

    def sanitise(text: str) -> str:
        nonlocal masked
        text, count = mask(text, strict=True, known=known)
        masked += count
        text = text.replace(str(Path.home()), "~")
        if people_pattern:
            text = people_pattern.sub("[OSOBA]", text)
        return text if len(text) <= MESSAGE_LIMIT else text[:MESSAGE_LIMIT] + "\n[... skrócono]"

    found: list[tuple[str, list[tuple[str, str, str]]]] = []
    folders: list[Path] = []
    if args.exports:
        for file in sorted(Path(args.exports).glob("*.txt")):
            found.append((mask(file.stem, strict=True)[0], parse_export(file)))
    else:
        files, folders = find_sessions(base, project_roots(project), set(args.exclude_session))
        seen: set[str] = set()
        for file in files:
            found.append((file.stem[:8], parse_session(file, seen, unknown)))

    sessions = []
    for order, (identifier, raw) in enumerate(found):
        messages, count = drop_progress_notes(raw)
        dropped += count
        if messages:
            stamps = [stamp for stamp, _, _ in messages if stamp] or [f"{order:06}"]
            size = sum(min(len(text), MESSAGE_LIMIT) for _, _, text in messages)
            sessions.append({"id": identifier, "first": min(stamps), "last": max(stamps), "messages": messages,
                             "chars": size, "dated": bool(messages[0][0])})

    # Newest sessions first, until the budget is used. The newest one is always read.
    newest_first = sorted(sessions, key=lambda s: s["last"], reverse=True)
    kept, used = [], 0
    for position, session in enumerate(newest_first):
        if position and args.max_chars and used + session["chars"] > args.max_chars:
            break
        kept.append(session)
        used += session["chars"]
    skipped = newest_first[len(kept):]
    kept.sort(key=lambda s: s["first"])

    def day(session: dict, key: str) -> str | None:
        return session[key][:10] if session["dated"] else None

    out = Path(args.out) / "sessions"
    chunks, current, size, days = [], [], 0, []

    def flush() -> None:
        nonlocal current, size, days
        if current:
            name = f"chunk-{len(chunks) + 1:03}.md"
            write_text(out / name, "\n".join(current) + "\n")
            chunks.append({"file": f"sessions/{name}", "chars": size, "date_from": min(days, default=None),
                           "date_to": max(days, default=None)})
            current, size, days = [], 0, []

    message_count = 0
    for session in kept:
        header = f"\n# sesja {session['id']} | {day(session, 'first') or 'brak daty'}\n"
        current.append(header)
        for timestamp, role, text in session["messages"]:
            stamp = timestamp[:16].replace("T", " ")
            block = f"[{role}{' ' + stamp if stamp else ''}] {sanitise(text)}\n"
            if size + len(block) > args.chunk_size and size:
                flush()
                current.append(header)
            current.append(block)
            size += len(block)
            message_count += 1
            if timestamp:
                days.append(timestamp[:10])
    flush()

    memory = []
    for folder in folders:
        for file in sorted((folder / "memory").glob("*.md")):
            memory.append(f"# {file.name}\n\n{sanitise(file.read_text(encoding='utf-8', errors='replace'))}\n")
    if memory:
        write_text(out / "memory.md", "\n".join(memory))

    index = {
        "sessions": len(kept),
        "messages": message_count,
        "date_from": min((d for d in (day(s, "first") for s in kept) if d), default=None),
        "date_to": max((d for d in (day(s, "last") for s in kept) if d), default=None),
        "chunks": chunks,
        "memory_file": "sessions/memory.md" if memory else None,
        "skipped_older_sessions": {
            "count": len(skipped),
            "chars": sum(s["chars"] for s in skipped),
            "date_from": min((d for d in (day(s, "first") for s in skipped) if d), default=None),
            "date_to": max((d for d in (day(s, "last") for s in skipped) if d), default=None),
        },
        "max_chars": args.max_chars,
        "masked_values": masked,
        "dropped_progress_notes": dropped,
        "skipped_unknown_entries": dict(unknown),
        "source": "exports" if args.exports else "jsonl",
        "generated": datetime.now().isoformat(timespec="seconds"),
    }
    write_json(out / "index.json", index)
    print(f"sessions read: {index['sessions']}, messages: {message_count}, range: {index['date_from']} .. {index['date_to']}")
    print(f"chunks: {len(chunks)}, memory files: {len(memory)}, masked values: {masked}, progress notes dropped: {dropped}")
    if skipped:
        older = index["skipped_older_sessions"]
        print(f"older sessions skipped by the size limit: {older['count']} ({older['date_from']} .. {older['date_to']}); "
              "--max-chars 0 reads everything")
    print(f"skipped unknown entries: {sum(unknown.values())} {dict(unknown) or ''}")
    if not kept:
        print("no sessions found; continue without them")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
