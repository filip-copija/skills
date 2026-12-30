"""Build a throwaway copy of sample_project with git history, sessions and fake secrets.

Secrets are random and exist only in the output folder, never in this repository.
With --config-dir ~/.claude the fake sessions land where a real Claude Code session will find them.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import re
import shutil
import string
import subprocess
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWNER = ("Anna Nowak", "anna@example.com")
TEAMMATE = ("Marek Zieliński", "marek@example.com")
RNG = random.SystemRandom()


def chars(length: int, alphabet: str = string.ascii_letters + string.digits) -> str:
    return "".join(RNG.choice(alphabet) for _ in range(length))


def password() -> str:
    body = [RNG.choice(s) for s in (string.ascii_lowercase, string.ascii_uppercase, string.digits)] + list(chars(11))
    RNG.shuffle(body)
    return "".join(body) + "!" + RNG.choice(string.digits)


def make_secrets() -> dict[str, str]:
    encode = lambda data: base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")  # noqa: E731
    dashes = "-" * 5
    key = "\n".join(base64.b64encode(os.urandom(48)).decode() for _ in range(4))
    return {
        "db_password": password(),
        "webhook": "whsec" + "_" + chars(32),
        "github": "ghp" + "_" + chars(36),
        "aws_id": "AK" + "IA" + chars(16, string.ascii_uppercase + string.digits),
        "aws_key": chars(40, string.ascii_letters + string.digits + "+/"),
        "llm": "sk-" + "ant-" + chars(48),
        "jwt": f"{encode({'alg': 'HS256', 'typ': 'JWT'})}.{encode({'sub': chars(10)})}.{chars(43)}",
        "hex": os.urandom(32).hex(),
        "admin_password": password(),
        "private_key": f"{dashes}BEGIN PRIVATE KEY{dashes}\n{key}\n{dashes}END PRIVATE KEY{dashes}",
    }


class Session:
    """Writes entries shaped like Claude Code 2.1.358 transcripts."""

    def __init__(self, folder: Path, cwd: Path, start: str, branch: str = "main"):
        self.id = str(uuid.uuid4())
        self.path = folder / f"{self.id}.jsonl"
        self.cwd, self.branch, self.day, self.minute = str(cwd), branch, start, 0
        self.parent: str | None = None
        self.lines: list[str] = []
        self.raw({"type": "queue-operation", "operation": "enqueue", "sessionId": self.id, "timestamp": self.now()})

    def now(self) -> str:
        self.minute += 1
        return f"{self.day}T{9 + self.minute // 60:02}:{self.minute % 60:02}:00.000Z"

    def raw(self, entry: dict | str) -> None:
        self.lines.append(entry if isinstance(entry, str) else json.dumps(entry, ensure_ascii=False))

    def entry(self, kind: str, content, **extra) -> None:
        identifier = str(uuid.uuid4())
        message = {"role": kind, "content": content}
        if kind == "assistant":
            message.update(id="msg_" + chars(20), type="message", model="claude-opus-5-6", stop_reason="end_turn",
                           usage={"input_tokens": 1, "output_tokens": 1})
        self.raw({"parentUuid": self.parent, "isSidechain": False, "type": kind, "message": message, "uuid": identifier,
                  "timestamp": self.now(), "userType": "external", "entrypoint": "cli", "cwd": self.cwd,
                  "sessionId": self.id, "version": "2.1.358", "gitBranch": self.branch, **extra})
        self.parent = identifier

    def user(self, text: str, **extra) -> None:
        self.entry("user", text, **extra)

    def claude(self, text: str) -> None:
        self.entry("assistant", [{"type": "thinking", "thinking": "wewnętrzne", "signature": "x"}])
        self.entry("assistant", [{"type": "text", "text": text}])

    def tool(self, name: str, data: dict, result: str) -> None:
        identifier = "toolu_" + chars(20)
        self.entry("assistant", [{"type": "tool_use", "id": identifier, "name": name, "input": data}])
        self.entry("user", [{"type": "tool_result", "tool_use_id": identifier, "content": result}], toolUseResult=result)

    def save(self) -> None:
        self.raw({"type": "last-prompt", "leafUuid": self.parent, "sessionId": self.id})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8", newline="\n")


def folder_for(config: Path, cwd: Path) -> Path:
    return config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))[:200]


def write_sessions(config: Path, project: Path, worktree: Path, s: dict[str, str]) -> list[str]:
    env_text = (project / ".env").read_text(encoding="utf-8")

    a = Session(folder_for(config, project), project, "2026-12-08")
    a.user("<command-name>/clear</command-name>")
    a.user(f"<system-reminder>token {s['llm']}</system-reminder>Suma zamówienia wychodzi 0.30000000000000004 zamiast 0.30. "
           f"Zobacz, co jest w konfiguracji. Baza ma hasło {s['admin_password']} dla konta admin.")
    a.tool("Read", {"file_path": str(project / ".env")}, env_text)
    a.claude("Problem to typ float. Proponuję trzymać kwoty jako liczby całkowite w groszach. Decimal też by zadziałał, "
             "ale przy zapisie do JSON łatwo znowu zamienić go na float.")
    a.user("Dobra, robimy grosze wszędzie: w bazie, w API i w testach.")
    a.claude("Zrobione. Kolumny i pola mają końcówkę _grosze, a cenę liczy price_order w app/services/pricing.py.")
    a.raw({"type": "quantum-state", "sessionId": a.id, "payload": s["hex"]})
    a.raw("{to nie jest poprawny JSON")
    a.save()

    b = Session(folder_for(config, project), project / "app", "2026-12-12")
    b.user("Po make dev API od razu pada:\nsqlalchemy.exc.OperationalError: connection refused\n"
           f"DATABASE_URL=postgresql+psycopg://orders:{s['db_password']}@db:5432/orders\nPAYMENT_WEBHOOK_SECRET={s['webhook']}")
    b.claude("API startuje szybciej niż PostgreSQL. Dodałem healthcheck do usługi db oraz depends_on z warunkiem "
             "service_healthy, więc API poczeka, aż baza zacznie przyjmować połączenia.")
    b.user("Działa. A webhook płatności? Operator potrafi wysłać to samo powiadomienie dwa razy.")
    b.claude("Webhook zostawia pierwszą datę w paid_at, więc drugie powiadomienie niczego nie zmienia. "
             f"Do testu użyłem nagłówka Authorization: Bearer {s['jwt']}")
    b.user("Kiedyś dorobimy wysyłkę faktur mailem, ale nie teraz.")
    b.entry("user", "To jest wiadomość subagenta", isSidechain=True)
    b.user("Podsumowanie po kompaktowaniu " + s["github"], isCompactSummary=True)
    b.raw({"type": "quantum-state", "sessionId": b.id})
    b.save()

    c = Session(folder_for(config, worktree), worktree, "2026-12-15", "try-redis-cache")
    c.user(f"Marek Zieliński proponuje cache zamówień w Redis. Spróbuj. Klucz AWS do testów: {s['aws_id']} / {s['aws_key']}")
    c.claude("Dodałem Redis jako cache odczytu GET /orders/{order_id} i zmienną REDIS_URL.")
    c.user("Pomiar: odczyt z bazy trwa 3 ms, z cache 2 ms, a trzeba pilnować unieważniania po płatności. "
           "Nie warto. Wycofaj Redis, zostajemy przy samym PostgreSQL.")
    c.claude("Wycofane. W .env.example została jeszcze zmienna REDIS_URL, kod jej nie używa.")
    c.user(f"Klucz do serwera na przyszłość:\n{s['private_key']}\ni token {s['github']}, wyślij do marek@example.com")
    c.save()

    other = project.with_name(project.name + "-old")
    d = Session(folder_for(config, other), other, "2026-12-01")
    d.user("OBCY-PROJEKT: to nie powinno trafić do wyniku")
    d.save()

    memory = folder_for(config, project) / "memory"
    memory.mkdir(parents=True, exist_ok=True)
    (memory / "MEMORY.md").write_text("- [Kwoty](amounts.md): zawsze w groszach\n", encoding="utf-8")
    (memory / "amounts.md").write_text(
        f"Kwoty zapisujemy w groszach. Hasło do bazy: {s['db_password']}\n", encoding="utf-8")
    return [str(folder_for(config, path)) for path in (project, worktree, other)]


def git(project: Path, *args: str, author: tuple[str, str] = OWNER, date: str = "2026-12-08T10:00:00+01:00") -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": author[0], "GIT_AUTHOR_EMAIL": author[1], "GIT_COMMITTER_NAME": author[0],
           "GIT_COMMITTER_EMAIL": author[1], "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True, env=env)


def build(out: Path, config: Path | None = None) -> dict:
    out = out.expanduser().resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"output folder is not empty: {out}")
    project, worktree = out / "orders-api", out / "orders-api-redis"
    config = (config or out / "claude-config").expanduser().resolve()
    shutil.copytree(HERE / "sample_project", project,
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".env"))
    git(project, "init", "-b", "main")
    git(project, "config", "user.name", OWNER[0])
    git(project, "config", "user.email", OWNER[1])
    git(project, "config", "core.autocrlf", "false")
    git(project, "add", "-A")
    git(project, "commit", "-m", "Store amounts as integers in grosze")
    health = project / "docker-compose.yml"
    original = health.read_text(encoding="utf-8")
    health.write_text(original.replace("retries: 15", "retries: 10"), encoding="utf-8", newline="\n")
    git(project, "commit", "-am", "Wait for the database before starting the API", date="2026-12-12T11:00:00+01:00")
    health.write_text(original, encoding="utf-8", newline="\n")
    git(project, "commit", "-am", "Give the database more time to start", author=TEAMMATE, date="2026-12-13T09:00:00+01:00")
    git(project, "worktree", "add", "-b", "try-redis-cache", str(worktree))

    secrets = make_secrets()
    (project / ".env").write_text(
        f"POSTGRES_PASSWORD={secrets['db_password']}\n"
        f"DATABASE_URL=postgresql+psycopg://orders:{secrets['db_password']}@db:5432/orders\n"
        f"PAYMENT_WEBHOOK_SECRET={secrets['webhook']}\nAPP_ENV=development\nLOG_LEVEL=INFO\n"
        f"INTERNAL_SIGNING_KEY={secrets['hex']}\n", encoding="utf-8", newline="\n")
    folders = write_sessions(config, project, worktree, secrets)
    result = {"project": str(project), "config": str(config), "session_folders": folders, "secrets": secrets}
    (out / "secrets.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def leaks(folder: Path, secrets: dict[str, str]) -> list[str]:
    """Secrets (or a 12-character part of them) found in any file of the folder."""
    found = []
    for file in folder.rglob("*"):
        if file.is_file():
            data = file.read_bytes().decode("utf-8", errors="ignore")
            for name, value in secrets.items():
                lines = [v for v in value.splitlines() if not v.startswith("-----")]
                if any(line[i : i + 12] in data for line in lines for i in range(0, max(1, len(line) - 11))):
                    found.append(f"{file.name}: {name}")
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="new, empty folder for the project")
    parser.add_argument("--config-dir", help="Claude Code config folder for the fake sessions; default: inside --out")
    args = parser.parse_args()
    built = build(Path(args.out), Path(args.config_dir) if args.config_dir else None)
    print(json.dumps({k: v for k, v in built.items() if k != "secrets"}, indent=2))
