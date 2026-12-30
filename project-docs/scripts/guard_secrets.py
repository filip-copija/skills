"""PreToolUse hook: block reading real env files, secret files and raw transcripts.

Exit 2 blocks the call. Any internal error also exits 2, so the guard fails closed.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SKIP_DIRS, glob_matches_secret, is_secret_path  # noqa: E402

DUMP_COMMANDS = [
    (re.compile(r"(?:^|[;&|(`]\s*|\n\s*)(?:env|printenv|export\s+-p|set|declare\s+-x)\s*(?:$|[|;&>\n)])", re.I),
     "it prints environment variables"),
    (re.compile(r"\bprintenv\s+\w", re.I), "it prints environment variables"),
    (re.compile(r"\b(?:gci|ls|dir|get-childitem|get-item)\s+env:", re.I), "it prints environment variables"),
    (re.compile(r"/proc/[\w$]+/environ"), "it prints environment variables"),
    (re.compile(r"\bdocker(?:-compose|\s+compose)\b[^;&|\n]*\bconfig\b(?![^;&|\n]*--(?:services|images|volumes|profiles|quiet|networks))"),
     "docker compose config prints values from .env; use docker compose config --services"),
    (re.compile(r"\bdocker\s+(?:container\s+)?inspect\b"), "docker inspect prints container environment"),
]
RECURSIVE_GREP = re.compile(r"(?:^|[;&|\n]\s*)(?:e|f|z)?grep\s+(?:-\S+\s+)*-(?:\w*[rR]\w*|-recursive|-dereference-recursive)\b")
UNRESTRICTED_RG = re.compile(r"\brg\b[^;&|\n]*(?:\s-u{1,3}\b|--hidden|--no-ignore|--unrestricted|\s-\.)")


def deny(reason: str) -> None:
    print(f"project-docs guard: blocked, {reason}. Names of variables are in .env.example and in the collected "
          "project.json; session text is in the masked workspace files. This guard stays active until /clear.",
          file=sys.stderr)
    raise SystemExit(2)


def is_transcript(path: str) -> bool:
    text = path.replace("\\", "/").lower()
    config = os.environ.get("CLAUDE_CONFIG_DIR", "").replace("\\", "/").lower().rstrip("/")
    inside = "/.claude/" in "/" + text or (config and text.startswith(config + "/")) or "claude_config_dir" in text
    return bool(inside and re.search(r"(/projects/.*(\.jsonl|\*)|/history\.jsonl|/paste-cache/|/file-history/)", text))


def check_path(raw: str, cwd: str) -> None:
    if not raw:
        return
    path = Path(os.path.expanduser(raw))
    path = path if path.is_absolute() else Path(cwd) / path
    if is_secret_path(raw) or is_secret_path(os.path.realpath(path)):
        deny(f"{Path(raw).name} may contain secrets")
    if is_transcript(str(path)):
        deny("raw transcripts may contain secrets")


def secrets_below(folder: Path, pattern: str | None, budget: int = 20000) -> list[str]:
    found = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            budget -= 1
            if is_secret_path(name) and (not pattern or fnmatch.fnmatch(name, Path(pattern).name)):
                found.append(os.path.join(root, name))
        if budget < 0 or len(found) >= 40:
            break
    return found


def ignored_by_git(folder: Path, paths: list[str]) -> bool:
    """True when git ignores every path. The Grep tool skips such files."""
    try:
        result = subprocess.run(["git", "-C", str(folder), "check-ignore", "--", *paths], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and len(result.stdout.splitlines()) == len(paths)


def check_shell(command: str, cwd: str) -> None:
    for pattern, reason in DUMP_COMMANDS:
        if pattern.search(command):
            deny(reason)
    stripped = re.sub(r"--env-file(?:=|\s+)\S+", " ", command)
    for token in re.split(r"[\s\"'`;|&()<>=,{}]+", stripped):
        token = token.lstrip("@")
        candidates = [token, token.rsplit(":", 1)[-1]]
        for candidate in candidates:
            name = re.split(r"[\\/]", candidate)[-1]
            if name and (is_secret_path(candidate) or glob_matches_secret(name)):
                deny(f"{name} may contain secrets")
            if is_transcript(candidate) or is_transcript("~/" + candidate):
                deny("raw transcripts may contain secrets")
            if name and not re.search(r"[*?]", candidate):
                full = Path(cwd) / os.path.expanduser(candidate)
                if full.is_symlink() and is_secret_path(os.path.realpath(full)):
                    deny(f"{name} points to a secret file")
    if RECURSIVE_GREP.search(command) and not re.search(r"--include|--exclude", command) or UNRESTRICTED_RG.search(command):
        named = [Path(cwd) / t for t in re.split(r"[\s\"']+", command) if t and not t.startswith("-")]
        for folder in [p for p in named if p.is_dir()] or [Path(cwd)]:
            found = secrets_below(folder, None)
            if found:
                deny(f"a recursive search would print {Path(found[0]).name}; use the Grep tool or git grep")


def main() -> None:
    event = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace"))
    tool = event.get("tool_name", "")
    data = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    if tool in {"Bash", "PowerShell", "Monitor"}:
        check_shell(str(data.get("command", "")), cwd)
        return
    for key in ("file_path", "notebook_path", "path"):
        check_path(str(data.get(key) or ""), cwd)
    if tool == "Grep":
        pattern = str(data.get("glob") or "")
        if "!" not in pattern and (is_secret_path(pattern) or glob_matches_secret(pattern)):
            deny(f"{pattern} matches secret files")
        folder = Path(cwd) / os.path.expanduser(str(data.get("path") or "."))
        if data.get("output_mode") == "content" and folder.is_dir():
            found = secrets_below(folder, pattern or None)
            if found and not ignored_by_git(folder, found):
                deny(f"the search would print {Path(found[0]).name}, which git does not ignore; "
                     "narrow the search with a glob such as *.py")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:  # noqa: BLE001
        print(f"project-docs guard: internal error, call blocked: {type(error).__name__}", file=sys.stderr)
        raise SystemExit(2)
