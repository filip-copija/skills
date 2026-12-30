"""Run with: python3 -m unittest discover -s tests -v"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "project-docs" / "scripts"
sys.path[:0] = [str(SCRIPTS), str(REPO / "tests"), str(REPO / "tools")]
import make_fixture  # noqa: E402
from common import is_secret_path, mask, secret_spans  # noqa: E402
from project_index import ProjectIndex  # noqa: E402


def run(script: str, *args, stdin: str | None = None, env: dict | None = None, cwd: Path | None = None):
    return subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *map(str, args)], input=stdin, cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONUTF8": "1", **(env or {})})


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="pd-test-"))
        fixture = make_fixture.build(cls.tmp / "fixture")
        cls.project, cls.config, cls.secrets = Path(fixture["project"]), Path(fixture["config"]), fixture["secrets"]
        cls.work = cls.tmp / "work"
        cls.collected = run("collect_project.py", "--project", cls.project, "--out", cls.work)
        cls.extracted = run("extract_sessions.py", "--project", cls.project, "--config-dir", cls.config, "--out", cls.work)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


class CollectTest(Base):
    def test_finds_planted_problems(self):
        data = json.loads((self.work / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(data["env"]["missing_in_example"], ["PAYMENT_WEBHOOK_SECRET"])
        self.assertEqual(data["env"]["unused_in_code"], ["REDIS_URL"])
        self.assertEqual([c["command"] for c in data["stale_document_commands"]], ["make start"])
        self.assertEqual(data["git"]["author"], make_fixture.OWNER[0])
        self.assertEqual(data["author_notes"], "docs/project-guide/author-notes.md")
        self.assertEqual((data["existing_guide"], data["secret_files_not_read"]), (None, [".env"]))

    def test_changes_since_the_last_guide(self):
        first = subprocess.run(["git", "-C", str(self.project), "rev-list", "--max-parents=0", "HEAD"],
                               capture_output=True, text=True).stdout.strip()[:7]
        guide = write(self.project / "docs/project-guide/project-guide.md", f'---\ncommit: "{first}"\ndate: "2026-12-08"\n---\n')
        try:
            run("collect_project.py", "--project", self.project, "--out", self.tmp / "w-guide")
        finally:
            guide.unlink()
        data = json.loads((self.tmp / "w-guide/project.json").read_text(encoding="utf-8"))["existing_guide"]
        self.assertEqual(len(data["changes_since"]["commits"]), 2)
        self.assertEqual(data["changes_since"]["files"], [])  # the two commits cancel each other out
        self.assertEqual(data["to_fill_in"], 0)

    def test_env_detection_in_other_languages(self):
        root = self.tmp / "polyglot"
        write(root / "a.ts", "const u = process.env.API_URL ?? 'http://x';\nconst { DB_HOST, DB_PORT = 5432 } = process.env;")
        write(root / "b.go", 'os.Getenv("GO_PORT")')
        write(root / "c.py", "class Settings(BaseSettings):\n    api_token: str\n    debug: bool = False\n")
        write(root / "d.cs", 'Environment.GetEnvironmentVariable("CS_MODE")')
        write(root / "env.ts", "export const env = z.object({\n  JWT_SECRET: z.string(),\n  PORT: z.number().default(3000),\n}).parse(process.env);")
        report = ProjectIndex(root).env_report()
        variables = report["variables"]
        self.assertEqual(set(variables), {"API_URL", "DB_HOST", "DB_PORT", "GO_PORT", "API_TOKEN", "DEBUG", "CS_MODE",
                                          "JWT_SECRET", "PORT"})
        self.assertEqual([variables[n]["required"] for n in ("API_URL", "API_TOKEN", "DEBUG", "DB_PORT", "JWT_SECRET", "PORT")],
                         ["optional", "required", "optional", "optional", "required", "optional"])
        self.assertEqual(report["check_manually"], ["JWT_SECRET", "PORT"])
        self.assertNotIn("JWT_SECRET", report["missing_in_example"])

    def test_commands(self):
        index = ProjectIndex(self.project)
        good = ["make dev", "docker compose exec api alembic upgrade head", "python -m scripts.seed", "cp .env.example .env",
                "docker compose up -d db", "uvicorn app.main:app --reload", "pytest tests/test_pricing.py",
                "docker compose logs -f api", "make migration m=\"add notes\"", "pip install -r requirements-dev.txt"]
        bad = ["make start", "npm run dev", "docker compose exec web sh", "python run.py", "python -m app.worker",
               "uvicorn app.main:application", "docker compose -f prod.yml up", "pytest tests/test_none.py", "./start.sh"]
        for command in good:
            self.assertNotIn("missing", [s for s, _ in index.check_command(command)], command)
        for command in bad:
            self.assertIn("missing", [s for s, _ in index.check_command(command)], command)

    def test_commands_in_a_monorepo(self):
        root = self.tmp / "mono"
        write(root / "package.json", '{"workspaces": ["apps/*"], "scripts": {"lint": "eslint ."}}')
        write(root / "apps/web/package.json", '{"scripts": {"dev": "vite", "build": "vite build"}}')
        write(root / "scripts/seed.ts", "")
        write(root / "Makefile", "include ops/*.mk\n\nbuild:\n\tnpm run build\n")
        write(root / "ops/deploy.mk", "release:\n\techo ok\n")
        write(root / "ops/stack.yml", "services:\n  api:\n    image: x\n")
        index = ProjectIndex(root)
        good = ["pnpm --filter web dev", "pnpm -F web build", "yarn workspace web dev", "npm --prefix apps/web run dev",
                "npm run dev -w web", "pnpm -r build", "bun run scripts/seed.ts", "make release", "make -f ops/deploy.mk release",
                "docker compose -f ops/stack.yml up -d api", "cd apps/web && npm run dev"]
        bad = ["pnpm dev", "npm run nope -w web", "bun run scripts/none.ts", "make nothing", "make -f ops/none.mk release",
               "docker compose -f ops/stack.yml up -d web"]
        for command in good:
            self.assertNotIn("missing", [s for s, _ in index.check_command(command)], command)
        for command in bad:
            self.assertIn("missing", [s for s, _ in index.check_command(command)], command)


class SessionTest(Base):
    def test_no_secret_in_workspace(self):
        self.assertEqual(make_fixture.leaks(self.work, self.secrets), [])

    def test_masking_is_reliable(self):
        for _ in range(150):
            secrets = make_fixture.make_secrets()
            text = (f"hasło {secrets['db_password']} dla konta\nurl postgres://u:{secrets['db_password']}@h/db\n"
                    f"klucz {secrets['aws_id']} / {secrets['aws_key']}\n{secrets['private_key']}\n"
                    f"x {secrets['hex']} {secrets['jwt']} {secrets['llm']} {secrets['github']} {secrets['webhook']}")
            masked, _ = mask(text, strict=True, known=frozenset({"app/api/v2/login.py"}))
            for name, value in secrets.items():
                self.assertNotIn(value, masked, name)

    def test_names_from_the_repository_stay_readable(self):
        known = frozenset({"app/api/v2/login.py", "orders_v2", "refresh_token2"})
        line = "Token odświeża refresh_token2 w app/api/v2/login.py:12, dostęp do orders_v2 przez python3.13"
        self.assertEqual(mask(line, strict=True, known=known), (line, 0))
        self.assertEqual(mask("hasło admina to Wiosna2026x", strict=True, known=known)[1], 1)
        self.assertEqual(mask(line, strict=True)[1], 3)

    def test_content(self):
        index = json.loads((self.work / "sessions/index.json").read_text(encoding="utf-8"))
        text = "".join((self.work / c["file"]).read_text(encoding="utf-8") for c in index["chunks"])
        self.assertEqual((index["sessions"], index["skipped_older_sessions"]["count"]), (3, 0))
        self.assertEqual(index["skipped_unknown_entries"], {"quantum-state": 2, "<invalid json>": 1})
        self.assertEqual((index["date_from"], index["date_to"]), ("2026-12-08", "2026-12-15"))
        for wanted in ("groszach", "healthcheck", "Wycofaj Redis", "app/services/pricing.py"):
            self.assertIn(wanted, text)
        for unwanted in ("OBCY-PROJEKT", "wewnętrzne", "subagenta", "kompaktowaniu", "/clear", "Zieliński", "marek@"):
            self.assertNotIn(unwanted, text)

    def test_size_limit_keeps_the_newest_sessions(self):
        project, config = self.tmp / "big/project", self.tmp / "big/config"
        project.mkdir(parents=True)
        for day in range(1, 7):
            session = make_fixture.Session(make_fixture.folder_for(config, project), project, f"2026-11-{day:02}")
            session.user(f"Zadanie numer {day}. " + "Opis zadania. " * 30)
            for _ in range(5):
                session.entry("assistant", [{"type": "text", "text": "Teraz sprawdzam kolejny plik."}])
                session.tool("Bash", {"command": "ls"}, "wynik")
            session.claude(f"Podsumowanie dnia {day}. " + "Wniosek z pracy. " * 30)
            session.save()
        run("extract_sessions.py", "--project", project, "--config-dir", config, "--out", self.tmp / "big/w", "--max-chars", 2500)
        index = json.loads((self.tmp / "big/w/sessions/index.json").read_text(encoding="utf-8"))
        text = (self.tmp / "big/w/sessions/chunk-001.md").read_text(encoding="utf-8")
        self.assertEqual((index["sessions"], index["skipped_older_sessions"]["count"]), (2, 4))
        self.assertEqual((index["date_from"], index["skipped_older_sessions"]["date_to"]), ("2026-11-05", "2026-11-04"))
        self.assertEqual(index["dropped_progress_notes"], 30)
        self.assertIn("Podsumowanie dnia 6", text)
        self.assertNotIn("Teraz sprawdzam", text)
        run("extract_sessions.py", "--project", project, "--config-dir", config, "--out", self.tmp / "big/w0", "--max-chars", 0)
        self.assertEqual(json.loads((self.tmp / "big/w0/sessions/index.json").read_text(encoding="utf-8"))["sessions"], 6)

    def test_no_sessions(self):
        result = run("extract_sessions.py", "--project", self.project, "--config-dir", self.tmp / "none", "--out", self.tmp / "w2")
        self.assertEqual(result.returncode, 0)
        self.assertIn("no sessions found", result.stdout)

    def test_exports(self):
        write(self.tmp / "exports/a.txt",
              f"❯ Popraw testy, token {self.secrets['github']}\n\n● Poprawione.\n  Druga linia.\n\n● Bash(cat x)\n  ⎿  WYNIK\n")
        run("extract_sessions.py", "--project", self.project, "--exports", self.tmp / "exports", "--out", self.tmp / "w3")
        text = (self.tmp / "w3/sessions/chunk-001.md").read_text(encoding="utf-8")
        self.assertIn("Druga linia.", text)
        self.assertNotIn("WYNIK", text)
        self.assertNotIn(self.secrets["github"], text)


class GuardTest(Base):
    def decide(self, tool: str, cwd: Path | None = None, **data) -> int:
        event = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": data, "cwd": str(cwd or self.project)}
        return run("guard_secrets.py", stdin=json.dumps(event), env={"CLAUDE_CONFIG_DIR": str(self.config)}).returncode

    def test_blocks(self):
        transcript = next(self.config.rglob("*.jsonl"))
        cases = [
            ("Read", {"file_path": str(self.project / ".env")}), ("Read", {"file_path": ".env.production"}),
            ("Read", {"file_path": "C:\\repo\\.env"}), ("Read", {"file_path": "certs/server.pem"}),
            ("Read", {"file_path": "appsettings.Development.json"}), ("Read", {"file_path": str(transcript)}),
            ("Grep", {"pattern": "x", "glob": ".env*"}), ("Edit", {"file_path": ".env"}),
            ("Write", {"file_path": ".env", "content": "A=1"}),
        ] + [("Bash", {"command": c}) for c in (
            "cat .env", "cat ./.env | head", "head -n1 '.env'", "source .env && echo $X", "cat .env*", "cat .e*",
            "python3 -c \"print(open('.env').read())\"", "printenv", "env | sort", "docker compose config", "git show HEAD:.env",
            "grep -rn PASSWORD .", "rg -uu PASSWORD", f"cat {transcript}", "cp .env /tmp/x", "cp .env.example .env",
            "docker inspect api",
        )] + [("PowerShell", {"command": "Get-Content .env"}), ("PowerShell", {"command": "gci env:"})]
        for tool, data in cases:
            self.assertEqual(self.decide(tool, **data), 2, f"{tool} {data}")

    def test_allows(self):
        cases = [
            ("Read", {"file_path": ".env.example"}), ("Read", {"file_path": "app/config.py"}),
            ("Read", {"file_path": "appsettings.json"}), ("Grep", {"pattern": "x"}),
            ("Grep", {"pattern": "x", "output_mode": "content"}),  # .env is ignored by git, so Grep skips it
            ("Write", {"file_path": "docs/project-guide/project-guide.md", "content": "cp .env.example .env"}),
        ] + [("Bash", {"command": c}) for c in (
            "git grep -n PASSWORD", "ls -la", "cat .env.example", "docker compose config --services", "git log --oneline",
            "python3 scripts/collect_project.py --out /tmp/x", "grep -n environment docker-compose.yml",
            "grep -rn TODO app/", "docker compose --env-file .env up -d",
        )]
        for tool, data in cases:
            self.assertEqual(self.decide(tool, **data), 0, f"{tool} {data}")

    def test_search_is_blocked_when_git_does_not_ignore_the_secret(self):
        folder = self.tmp / "no-git"
        write(folder / ".env", "A=1\n")
        self.assertEqual(self.decide("Grep", cwd=folder, pattern="x", output_mode="content"), 2)
        self.assertEqual(self.decide("Grep", cwd=folder, pattern="x", output_mode="content", glob="*.py"), 0)

    def test_fails_closed(self):
        self.assertEqual(run("guard_secrets.py", stdin="not json").returncode, 2)

    @unittest.skipIf(os.name == "nt", "needs symlinks")
    def test_symlink(self):
        link = self.project / "notes.txt"
        link.symlink_to(self.project / ".env")
        try:
            self.assertEqual(self.decide("Read", file_path=str(link)), 2)
            self.assertEqual(self.decide("Bash", command="cat notes.txt"), 2)
        finally:
            link.unlink()


class SecretRulesTest(unittest.TestCase):
    def test_paths(self):
        for name in (".env", "a/.env.local", "prod.env", "id_rsa", "x.tfvars", "secrets/db.txt", ".aws/config", ".npmrc",
                     "src/appsettings.Production.json", "dbt/profiles.yml"):
            self.assertTrue(is_secret_path(name), name)
        for name in (".env.example", ".env.sample", "env.py", "app/secrets/manager.py", "id_rsa.pub", "keys.md", "C:/a/b.py",
                     "appsettings.json", "appsettings.Example.json"):
            self.assertFalse(is_secret_path(name), name)

    def test_ordinary_text_is_not_flagged(self):
        for text in ("`docker compose exec api alembic revision --autogenerate`", "migrations/versions/0001_create_orders.py",
                     "`PAYMENT_WEBHOOK_SECRET=<losowy tekst>`", "SECRET = os.environ[\"SECRET\"]", "convertUtf8ToBase64StringSafely",
                     "postgresql://UŻYTKOWNIK:<hasło>@HOST:5432/BAZA", "test_large_order_ships_free_of_charge", "openssl rand -hex 32"):
            self.assertEqual(secret_spans(text), [], text)


GUIDE = """---
title: "orders-api"
description: "API"
author: "Anna Nowak"
date: "{date}"
commit: "abc1234"
repo: "DO UZUPEŁNIENIA"
---

<!-- section:overview -->
## Projekt w 60 sekund

{overview}

<!-- section:quickstart -->
## Szybki start

```bash
git clone <adres repozytorium>
```

<!-- section:env -->
## Zmienne środowiskowe

Tekst.

| Zmienna | Do czego służy | Wymagana | Przykładowy format | Gdzie używana | Skąd wziąć wartość |
|---|---|---|---|---|---|
{rows}

<!-- section:gaps -->
## Luki

- brak
"""
ROW = "| `{name}` | {purpose} | tak | `x` | `a.py` | DO UZUPEŁNIENIA |"


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pd-merge-"))
        self.target = self.tmp / "docs" / "project-guide.md"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def merge(self, overview="Wersja 1.", names=("A_URL", "B_URL"), date="2026-01-01", purpose="cel", new: str | None = None,
              reset: str = "") -> dict:
        rows = "\n".join(ROW.format(name=n, purpose=purpose) for n in names)
        source = write(self.tmp / "new.md", new or GUIDE.format(overview=overview, rows=rows, date=date))
        result = run("merge_docs.py", "--new", source, "--target", self.target, "--report", self.tmp / "r.json", "--reset", reset)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads((self.tmp / "r.json").read_text(encoding="utf-8"))

    def edit(self, old: str, new: str) -> None:
        text = self.target.read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.target.write_text(text.replace(old, new, 1), encoding="utf-8")

    def text(self) -> str:
        return self.target.read_text(encoding="utf-8")

    def make_manual_edits(self) -> None:
        self.edit("Wersja 1.", "Moja wersja.")
        self.edit(ROW.format(name="A_URL", purpose="cel"), "| `A_URL` | cel | tak | `x` | `a.py` | sejf zespołu |")
        self.edit('repo: "DO UZUPEŁNIENIA"', 'repo: "https://github.com/x/y"')

    def test_untouched_guide_is_refreshed(self):
        self.merge()
        report = self.merge(overview="Wersja 2.", date="2026-02-02")
        self.assertIn("Wersja 2.", self.text())
        self.assertIn("2026-02-02", self.text())
        self.assertEqual((report["manual"], report["to_fill_in"]), ([], 3))

    def test_manual_edits_survive_every_run(self):
        self.merge()
        self.make_manual_edits()
        for i in (2, 3):
            report = self.merge(overview=f"Wersja {i}.", names=("A_URL", "B_URL", "C_URL"), purpose=f"cel {i}")
            text = self.text()
            self.assertIn("Moja wersja.", text)
            self.assertIn(f"| `A_URL` | cel {i} | tak | `x` | `a.py` | sejf zespołu |", text)
            self.assertIn("`C_URL`", text)
            self.assertIn('repo: "https://github.com/x/y"', text)
            self.assertEqual([p["section"] for p in report["proposals"]], ["overview"])

    def test_update_from_a_copy_does_not_forget_what_was_manual(self):
        """Updating starts from a copy of the guide. That must not turn manual edits into generated text."""
        self.merge()
        self.make_manual_edits()
        self.merge(new=self.text())
        self.merge(new=self.text())
        report = self.merge(overview="Wersja 4.", purpose="cel 4")
        text = self.text()
        self.assertIn("Moja wersja.", text)
        self.assertIn("| `A_URL` | cel 4 | tak | `x` | `a.py` | sejf zespołu |", text)
        self.assertIn('repo: "https://github.com/x/y"', text)
        self.assertIn("overview", report["manual"])

    def test_repository_address_goes_into_the_clone_command(self):
        self.merge()
        self.edit('repo: "DO UZUPEŁNIENIA"', 'repo: "https://github.com/x/y"')
        report = self.merge()
        self.assertIn("git clone https://github.com/x/y", self.text())
        self.assertNotIn("quickstart", report["manual"])
        self.assertEqual(self.merge(overview="Wersja 2.")["manual"], [])

    def test_reset_overwrites_sections_but_keeps_values_typed_by_the_author(self):
        self.merge()
        self.make_manual_edits()
        self.edit("Tekst.", "Mój tekst.")
        report = self.merge(overview="Wersja 2.", purpose="cel 2", reset="overview,env")
        text = self.text()
        self.assertIn("Wersja 2.", text)
        self.assertNotIn("Mój tekst.", text)
        self.assertIn("| `A_URL` | cel 2 | tak | `x` | `a.py` | sejf zespołu |", text)
        self.assertIn('repo: "https://github.com/x/y"', text)
        self.assertEqual(report["reset"], ["overview"])
        self.assertEqual(self.merge(overview="Wersja 3.", reset="all,nothing")["unknown_reset"], ["nothing"])
        self.assertIn("sejf zespołu", self.text())

    def test_removed_and_added_parts(self):
        self.merge()
        self.edit("<!-- section:gaps -->\n## Luki\n\n- brak\n", "<!-- section:contacts -->\n## Kontakt\n\nZespół sklepu.\n")
        report = self.merge(names=("B_URL",))
        self.assertIn("Zespół sklepu.", self.text())
        self.assertNotIn("## Luki", self.text())
        self.assertNotIn("A_URL", self.text())
        self.assertEqual(report["removed_by_user"], ["gaps"])
        self.merge(names=("B_URL",))
        self.assertIn("Zespół sklepu.", self.text())
        self.assertNotIn("## Luki", self.text())

    def test_without_lock_everything_is_kept(self):
        self.merge()
        self.target.with_name(".guide-lock.json").unlink()
        self.merge(overview="Wersja 2.")
        self.merge(overview="Wersja 3.")
        self.assertIn("Wersja 1.", self.text())

    def test_crlf_is_not_an_edit(self):
        self.merge()
        self.target.write_bytes(self.target.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.merge(overview="Wersja 2.")["manual"], [])


FACTS = {"project": {"name": "x", "summary": "x" * 30, "audience": "y"}, "commands": [], "env": [], "decisions": [],
         "problems": [], "gaps": [],
         "facts": [{"section": "overview", "statement": "API zamówień", "status": "confirmed",
                    "sources": [{"type": "code", "ref": "app/main.py"}]}]}
ENV = [{"name": n, "purpose": "p", "required": "yes", "format": "", "used_in": [], "in_example": n != "PAYMENT_WEBHOOK_SECRET"}
       for n in ("DATABASE_URL", "PAYMENT_WEBHOOK_SECRET", "POSTGRES_PASSWORD", "APP_ENV", "LOG_LEVEL", "FREE_SHIPPING_FROM",
                 "REDIS_URL")]


class ValidateTest(Base):
    def check(self, guide: str, facts: dict | None = None) -> str:
        path = write(self.tmp / "guide.md", guide)
        extra = ["--facts", write(self.tmp / "guide-facts.json", json.dumps(facts))] if facts else []
        return run("validate_docs.py", "guide", path, "--project", self.project, "--workspace", self.work, *extra).stdout

    def check_facts(self, **parts) -> str:
        path = write(self.tmp / "facts.json", json.dumps({**FACTS, "env": ENV, **parts}))
        return run("validate_docs.py", "facts", path, "--project", self.project).stdout

    def test_reports_planted_errors(self):
        body = ("Uruchom `make start`. Plik `app/nothing.py`, funkcja `no_such_function()`, zmienna `UNKNOWN_NAME`. "
                f"Token {self.secrets['github']}. Pomógł Marek Zieliński. "
                "Proponuję trzymać kwoty jako liczby całkowite w groszach. Decimal też by zadziałał, ale przy zapisie do JSON. "
                "Zobacz [luki](#gaps), [tutaj](#nowhere) i [start](#szybki-start).")
        output = self.check(GUIDE.format(overview=body, date="2026-01-01", rows="| `LOG_LEVEL` | a | nie | b | `app/db.py` | d |")
                            .replace("- brak", "- Zapytaj autora o resztę."))
        for expected in ("no make target: start", "path does not exist: app/nothing.py", "no_such_function()", "UNKNOWN_NAME",
                         "possible secret", "another person", "copied from a session", "DATABASE_URL is used in code",
                         "PAYMENT_WEBHOOK_SECRET is missing from the env example", "missing section: map",
                         "app/db.py does not mention LOG_LEVEL", "the reader cannot ask anyone", "left for the author to fill in",
                         "link #gaps works only in the PDF; use the heading anchor #luki", "broken internal link: #nowhere"):
            self.assertIn(expected, output)
        self.assertNotIn(self.secrets["github"], output)
        self.assertNotIn("#szybki-start", output)

    def test_tools_and_author_facts_are_announced(self):
        guide = GUIDE.format(overview="Sprawdź: `curl http://localhost:8000/health`.", date="2026-01-01", rows="")
        guide = guide.replace("<!-- section:env -->", "<!-- section:requirements -->\n## Wymagania\n\nPotrzebujesz `git`.\n\n<!-- section:env -->")
        fact = {"section": "deployment", "statement": "Produkcja na VPS", "status": "confirmed",
                "sources": [{"type": "author", "ref": "notatka"}]}
        output = self.check(guide, {**FACTS, "facts": [fact]})
        self.assertIn("requirements: curl is used in commands but not listed", output)
        self.assertNotIn("requirements: git", output)
        self.assertIn("facts known only from the author are not marked", output)
        self.assertNotIn("not marked", self.check(guide.replace("Sprawdź:", "Według autora projektu działa. Sprawdź:"), {**FACTS, "facts": [fact]}))

    def test_facts_need_hard_sources(self):
        fact = {"section": "overview", "statement": "Cache w Redis", "status": "confirmed"}
        output = self.check_facts(facts=[{**fact, "sources": [{"type": "session", "ref": "1234"}]}], env=[])
        self.assertIn("confirmed without a code", output)
        self.assertIn("missing variable DATABASE_URL", output)
        output = self.check_facts(facts=[{**fact, "sources": [{"type": "author", "ref": "notatka z 2026-12-16"}]}])
        self.assertIn("facts: 0 error(s)", output)

    def test_author_source_needs_the_notes_file(self):
        notes = self.project / "docs/project-guide/author-notes.md"
        hidden = notes.with_suffix(".hidden")
        notes.rename(hidden)
        try:
            output = self.check_facts(facts=[{"section": "overview", "statement": "Produkcja na VPS", "status": "confirmed",
                                              "sources": [{"type": "author", "ref": "rozmowa"}]}])
        finally:
            hidden.rename(notes)
        self.assertIn("an author source needs the answer written down", output)

    def test_command_the_static_check_gets_wrong(self):
        command = {"command": "nx run api:serve", "purpose": "start", "expected": "działa", "status": "confirmed",
                   "sources": [{"type": "code", "ref": "Makefile"}]}
        # check_command only warns about unknown tools; a missing make target is a real error
        broken = {**command, "command": "make serve"}
        self.assertIn("ERROR   commands[0]: make serve", self.check_facts(commands=[broken]))
        override = {"command": "make serve", "reason": "cel pochodzi z dołączanego pliku", "evidence": "Makefile"}
        self.assertIn("facts: 0 error(s), 1 warning(s)", self.check_facts(commands=[broken], overrides=[override]))
        self.assertIn("overrides[0]: source does not exist", self.check_facts(overrides=[{**override, "evidence": "none.mk"}]))
        executed = {**broken, "sources": [{"type": "executed", "ref": "uruchomiono w tej sesji"}]}
        self.assertIn("facts: 0 error(s), 1 warning(s)", self.check_facts(commands=[executed]))

        guide = GUIDE.format(overview="Uruchom `make serve`.", date="2026-01-01", rows="")
        facts = {**FACTS, "overrides": [override]}
        self.assertIn("say that this command was not confirmed automatically: make serve", self.check(guide, facts))
        output = self.check(guide.replace("- brak", "- Komendy `make serve` nie potwierdzono automatycznie."), facts)
        self.assertIn("accepted without a static check: make serve", output)
        self.assertNotIn("no make target", output)


class WorkspaceTest(Base):
    def test_create_and_clean(self):
        path = Path(run("workspace.py", "create", "--project", self.project).stdout.splitlines()[0])
        self.assertFalse(str(path).startswith(str(self.project)))
        (self.project / "app/new.py").write_text("x = 1\n", encoding="utf-8")
        try:
            result = run("workspace.py", "clean", path)
        finally:
            (self.project / "app/new.py").unlink()
        self.assertFalse(path.exists())
        self.assertIn("app/new.py", result.stdout)

    def test_existing_guide_is_copied_for_an_update(self):
        guide = write(self.project / "docs/project-guide/project-guide.md", "stary przewodnik\n")
        try:
            base = self.tmp / "scratch"
            copied = Path(run("workspace.py", "create", "--project", self.project, "--base", base).stdout.splitlines()[0])
            fresh = Path(run("workspace.py", "create", "--project", self.project, "--fresh").stdout.splitlines()[0])
            inside = run("workspace.py", "create", "--project", self.project, "--base", self.project / "tmp")
        finally:
            guide.unlink()
        self.assertEqual(copied.parent, base)
        self.assertEqual((copied / "project-guide.md").read_text(encoding="utf-8"), "stary przewodnik\n")
        self.assertFalse((fresh / "project-guide.md").exists())
        self.assertEqual(inside.returncode, 1)
        for path in (copied, fresh):
            self.assertEqual(run("workspace.py", "clean", path).returncode, 0)

    def test_refuses_other_folders(self):
        self.assertEqual(run("workspace.py", "clean", self.project).returncode, 1)
        self.assertTrue(self.project.exists())


class RenderTest(unittest.TestCase):
    def test_example(self):
        from render import find_browser, heading_pages
        if not find_browser():
            self.skipTest("no browser")
        with tempfile.TemporaryDirectory() as folder:
            guide = Path(folder) / "project-guide.md"
            shutil.copy(REPO / "project-docs/examples/project-guide.md", guide)
            result = run("render.py", guide)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["project-guide.md", "project-guide.pdf"])
            pages, count = heading_pages(guide.with_suffix(".pdf").read_bytes())
            self.assertGreater(count, 5)
            self.assertEqual(pages["projekt-w-60-sekund"], 3)
            self.assertGreater(pages["słowniczek"], pages["szybki-start"])
            self.assertIn("with page numbers", result.stdout)

    def test_browser_gets_no_network(self):
        import render
        commands = []

        def fake_run(command, **_):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch.object(render.subprocess, "run", fake_run):
            render.run_browser("browser", Path("scratch"), "--dump-dom", "file:///x.html")
        self.assertIn("--no-proxy-server", commands[0])
        self.assertIn("--host-resolver-rules=MAP * ~NOTFOUND", commands[0])

    def test_without_a_browser_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            guide = Path(folder) / "project-guide.md"
            shutil.copy(REPO / "project-docs/examples/project-guide.md", guide)
            result = run("render.py", guide, env={"PROJECT_DOCS_BROWSER": "/no/such/browser"})
            self.assertEqual(result.returncode, 2)
            self.assertIn("PROJECT_DOCS_BROWSER", result.stdout)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["project-guide.md"])


class PackageTest(unittest.TestCase):
    def test_package_frontmatter(self):
        import zipfile

        import build_package
        with tempfile.TemporaryDirectory() as folder:
            output = build_package.build(Path(folder) / "project-docs.skill")
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
                text = archive.read("project-docs/SKILL.md").decode("utf-8")
        source = [p for p in (REPO / "project-docs").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        self.assertEqual(len(names), len(source))
        keys = {line.split(":")[0] for line in text.split("---")[1].splitlines() if line and line[0].isalpha()}
        self.assertLessEqual(keys, build_package.ALLOWED_KEYS)
        self.assertLess(len((REPO / "project-docs/SKILL.md").read_text(encoding="utf-8").splitlines()), 500)


if __name__ == "__main__":
    unittest.main()
