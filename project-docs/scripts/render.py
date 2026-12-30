"""Render the Markdown guide to an A4 PDF. HTML is only an internal step and is not kept."""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "vendor"))
from common import (  # noqa: E402
    GUIDE_NAME, PLACEHOLDER, apply_repo, read_guide, secret_spans, split_frontmatter, split_sections, write_text,
)
from markdown_it import MarkdownIt  # noqa: E402
from validate_docs import slug  # noqa: E402

BROWSER_NAMES = (
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable",
    "chrome", "msedge", "brave-browser",
)


# --- browser --------------------------------------------------------------


def find_browser() -> str | None:
    configured = os.environ.get("PROJECT_DOCS_BROWSER")
    if configured:
        return configured if Path(configured).exists() else shutil.which(configured)
    for name in BROWSER_NAMES:
        path = shutil.which(name)
        if path:
            return path
    candidates = []
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base:
            candidates += [Path(base) / "Google/Chrome/Application/chrome.exe",
                           Path(base) / "Microsoft/Edge/Application/msedge.exe",
                           Path(base) / "Chromium/Application/chrome.exe"]
    candidates += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                   Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    return next((str(c) for c in candidates if c.exists()), None)


def scratch_dir(browser: str) -> str:
    """Snap browsers cannot read /tmp or hidden folders, so give them their own directory."""
    parent = None
    if os.name == "posix" and ("/snap/" in os.path.realpath(browser) or browser.startswith("/snap/")
                               or b"/snap/" in Path(browser).read_bytes()[:4000]):
        parent = Path.home() / "snap" / "chromium" / "common"
        parent.mkdir(parents=True, exist_ok=True)
    return tempfile.mkdtemp(prefix="project-docs-render-", dir=parent)


def run_browser(browser: str, scratch: Path, *arguments: str) -> str:
    command = [
        browser, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
        "--disable-background-networking", "--disable-component-update", "--allow-file-access-from-files",
        # The page is self-contained, so the browser gets no network: no proxy, and no host name resolves.
        "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND",
        f"--user-data-dir={scratch / 'profile'}", *arguments,
    ]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        command.insert(1, "--no-sandbox")
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if result.returncode:
        raise RuntimeError(f"browser failed ({result.returncode}): {result.stderr.strip()[-400:]}")
    return result.stdout


# --- look -----------------------------------------------------------------


def palette() -> dict[str, str]:
    """Colours from templates/styles.css, the only place where they are defined."""
    css = (ROOT / "templates/styles.css").read_text(encoding="utf-8")
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{3,8})\s*;", css))


def font_face_css() -> str:
    ranges = {
        "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,"
                 "U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
        "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,"
                     "U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF",
    }
    rules = []
    for family, stem, weights in (("Inter", "inter", "100 900"), ("Newsreader", "newsreader", "200 800")):
        for subset, unicode_range in ranges.items():
            data = base64.b64encode((ROOT / f"assets/fonts/{stem}-{subset}-wght-normal.woff2").read_bytes()).decode()
            rules.append(
                f"@font-face{{font-family:'{family}';font-style:normal;font-weight:{weights};font-display:swap;"
                f"src:url(data:font/woff2;base64,{data}) format('woff2');unicode-range:{unicode_range}}}"
            )
    return "\n".join(rules)


def render_diagrams(sources: list[str], browser: str, scratch: Path) -> list[str]:
    c = palette()
    theme = {
        "background": c["paper"], "primaryColor": c["paper"], "primaryBorderColor": c["brand"], "primaryTextColor": c["ink"],
        "secondaryColor": c["tint"], "secondaryBorderColor": c["brand"], "secondaryTextColor": c["ink"],
        "tertiaryColor": c["tint"], "tertiaryBorderColor": c["brand"], "tertiaryTextColor": c["ink"],
        "lineColor": c["brand"], "textColor": c["ink"], "mainBkg": c["paper"], "nodeBorder": c["brand"],
        "clusterBkg": c["tint"], "clusterBorder": c["brand"], "titleColor": c["ink"], "nodeTextColor": c["ink"],
        "edgeLabelBackground": c["paper"], "actorBkg": c["paper"], "actorBorder": c["brand"], "actorTextColor": c["ink"],
        "actorLineColor": c["brand"], "signalColor": c["ink"], "signalTextColor": c["ink"], "noteBkgColor": c["tint"],
        "noteTextColor": c["ink"], "noteBorderColor": c["brand"], "labelBoxBkgColor": c["tint"],
        "labelBoxBorderColor": c["brand"], "labelTextColor": c["ink"], "loopTextColor": c["ink"],
        "fontFamily": "Inter, sans-serif", "fontSize": "15px",
    }
    shutil.copy(ROOT / "vendor" / "mermaid.min.js", scratch / "mermaid.min.js")
    payload = json.dumps({"sources": sources, "theme": theme}).replace("<", "\\u003c")
    page = f"""<!doctype html><meta charset="utf-8"><style>{font_face_css()} body{{font-family:Inter}}</style>
<p>ąćęłńóśźż</p><script src="mermaid.min.js"></script><script>
const input = {payload};
(async () => {{
  const out = [];
  await Promise.all([document.fonts.load("15px Inter"), document.fonts.load("15px Inter", "ąęł")]);
  mermaid.initialize({{ startOnLoad: false, securityLevel: "strict", look: "classic", theme: "base",
    themeVariables: input.theme, fontFamily: "Inter, sans-serif", flowchart: {{ curve: "basis", padding: 12 }} }});
  for (let i = 0; i < input.sources.length; i++) {{
    try {{ out.push({{ svg: (await mermaid.render("diagram-" + i, input.sources[i])).svg }}); }}
    catch (error) {{ out.push({{ error: String(error.message || error) }}); }}
  }}
  const bytes = new TextEncoder().encode(JSON.stringify(out));
  let binary = ""; for (const b of bytes) binary += String.fromCharCode(b);
  const pre = document.createElement("pre"); pre.id = "result"; pre.textContent = btoa(binary); document.body.append(pre);
}})();
</script>"""
    source = scratch / "diagrams.html"
    write_text(source, page)
    dom = run_browser(browser, scratch, "--virtual-time-budget=20000", "--dump-dom", source.as_uri())
    match = re.search(r'<pre id="result">([^<]+)</pre>', dom)
    if not match:
        raise RuntimeError("the browser did not return any diagram")
    diagrams = json.loads(base64.b64decode(match[1]).decode("utf-8"))
    for i, item in enumerate(diagrams, 1):
        if "error" in item:
            raise RuntimeError(f"diagram {i} has a syntax error: {item['error'].splitlines()[0]}")
    return [item["svg"] for item in diagrams]


# --- document -------------------------------------------------------------


def table_labels(fragment: str) -> str:
    """Tables with five or more columns are printed as cards, one per row."""

    def convert(match: re.Match) -> str:
        table = match[0]
        labels = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<th[^>]*>(.*?)</th>", table, re.S)]
        if len(labels) < 5:
            return f'<div class="table-wrap">{table}</div>'
        rows = []
        for row in re.findall(r"<tr>.*?</tr>", table, re.S):
            position = iter(labels)
            rows.append(re.sub(r"<td", lambda _: f'<td data-label="{html.escape(html.unescape(next(position, "")))}"', row))
        body = "\n".join(rows[1:])
        return f'<div class="table-wrap wide"><table><thead>{rows[0]}</thead><tbody>{body}</tbody></table></div>'

    return re.sub(r"<table>.*?</table>", convert, fragment, flags=re.S)


def build_html(text: str, diagrams: list[str], pages: dict[str, int]) -> str:
    meta, body = split_frontmatter(text)
    preamble, sections = split_sections(apply_repo(meta.get("repo", ""), body))
    if not sections:
        sections = [("content", body)]
    parser = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    queue = iter(diagrams)

    def fence(tokens, i, options, env) -> str:
        token = tokens[i]
        language = token.info.strip().split(" ")[0]
        if language == "mermaid":
            svg = next(queue, None)
            if svg:
                return f'<figure class="diagram">{svg}</figure>\n'
        label = html.escape(language if language not in ("", "text") else "tekst")
        return f'<div class="code"><span class="lang">{label}</span><pre><code>{html.escape(token.content)}</code></pre></div>\n'

    def code_inline(tokens, i, options, env) -> str:
        text = tokens[i].content
        if len(text) <= 24:  # short code stays on one line
            return f'<code class="short">{html.escape(text)}</code>'
        breakable = re.sub(r"(?<=\w)(/|_|@|:(?=\d|//))(?=\w|/)", "\\1\u200b", text)
        return f"<code>{html.escape(breakable)}</code>".replace("\u200b", "<wbr>")

    parser.renderer.rules["fence"] = fence
    parser.renderer.rules["code_inline"] = code_inline
    used: set[str] = set()

    def anchor(title: str) -> str:
        base = identifier = slug(html.unescape(re.sub(r"<[^>]+>", "", title))) or "sekcja"
        n = 1
        while identifier in used:
            identifier, n = f"{base}-{n}", n + 1
        used.add(identifier)
        return identifier

    def entry(identifier: str, title: str) -> str:
        number = f'<span class="page">{pages[identifier]}</span>' if identifier in pages else ""
        return f'<a href="#{identifier}"><span class="title">{title}</span><span class="dots"></span>{number}</a>'

    navigation, content = [], []
    for key, markdown in sections:
        rendered = table_labels(parser.render(markdown))
        entries: list[str] = []

        def heading(match: re.Match) -> str:
            level, title = match[1], match[2]
            identifier = anchor(title)
            entries.append((level, entry(identifier, re.sub("<[^>]+>", "", title))))
            return f'<h{level} id="{identifier}">{title}</h{level}>'

        rendered = re.sub(r"<h([23])>(.*?)</h\1>", heading, rendered, flags=re.S)
        rendered = re.sub(r"<blockquote>\s*<p><strong>Ważne", '<blockquote class="important"><p><strong>Ważne', rendered)
        main = next((item for level, item in entries if level == "2"), "")
        sub = "".join(f"<li>{item}</li>" for level, item in entries if level == "3")
        if main:
            navigation.append(f"<li>{main}{f'<ul>{sub}</ul>' if sub else ''}</li>")
        content.append(f'<section><a class="alias" id="{html.escape(key)}"></a>\n{rendered}</section>')
    if preamble.strip():
        content.insert(0, f"<section>{table_labels(parser.render(preamble))}</section>")

    repo = html.escape(meta.get("repo", ""))
    to_fill_in = text.count(PLACEHOLDER)
    colours = palette()
    styles = (ROOT / "templates/styles.css").read_text(encoding="utf-8")
    styles = styles.replace("{{footer}}", re.sub(r'["\\\n<]', " ", meta.get("title", ""))).replace("{{muted}}", colours["muted"])
    values = {
        "title": html.escape(meta.get("title", GUIDE_NAME)),
        "description": html.escape(meta.get("description", "")),
        "author": html.escape(meta.get("author", "")),
        "date": html.escape(meta.get("date", "")),
        "commit": html.escape(meta.get("commit", "")),
        "repo": f'<a href="{repo}">{repo}</a>' if re.match(r"https?://", repo) else repo,
        "draft": f'<p class="draft">Wersja robocza. Pola do uzupełnienia przez autora: {to_fill_in}.</p>' if to_fill_in else "",
        "navigation": "\n".join(navigation),
        "content": "\n".join(content),
        "styles": font_face_css() + "\n" + styles,
    }
    template = (ROOT / "templates/page.html").read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values.get(m[1], m[0]), template)


# --- pdf ------------------------------------------------------------------


def heading_pages(pdf: bytes) -> tuple[dict[str, int], int]:
    """Read ({anchor: page number}, page count) from the named destinations that Chrome writes."""
    try:
        objects = {int(m[1]): m[2] for m in re.finditer(rb"(\d+) 0 obj\b(.*?)endobj", pdf, re.S)}
        catalog = next(body for body in objects.values() if re.search(rb"/Type\s*/Catalog\b", body))
        order: list[int] = []

        def walk(number: int) -> None:
            kids = re.search(rb"/Kids\s*\[(.*?)\]", objects[number], re.S)
            if kids and re.search(rb"/Type\s*/Pages\b", objects[number]):
                for kid in re.findall(rb"(\d+) 0 R", kids[1]):
                    walk(int(kid))
            else:
                order.append(number)

        walk(int(re.search(rb"/Pages (\d+) 0 R", catalog)[1]))
        destinations = objects[int(re.search(rb"/Dests (\d+) 0 R", catalog)[1])]
        pages = {}
        for name, page in re.findall(rb"/(\S+)\s*\[\s*(\d+) 0 R", destinations):
            raw = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), name)
            pages[urllib.parse.unquote(raw.decode("latin-1"))] = order.index(int(page)) + 1
        return pages, len(order)
    except (StopIteration, TypeError, KeyError, ValueError):
        return {}, 0


def print_pdf(page: str, browser: str, scratch: Path) -> bytes:
    source, output = scratch / "guide.html", scratch / "guide.pdf"
    write_text(source, page)
    output.unlink(missing_ok=True)
    run_browser(browser, scratch, "--no-pdf-header-footer", "--generate-pdf-document-outline",
                "--virtual-time-budget=5000", f"--print-to-pdf={output}", source.as_uri())
    if not output.is_file():
        raise RuntimeError("the browser did not create the PDF")
    return output.read_bytes()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("guide", help="path to project-guide.md")
    args = parser.parse_args()

    guide = Path(args.guide).resolve()
    text = read_guide(guide)
    found = secret_spans(text)
    if found:
        for start, _, kind in found:
            print(f"ERROR   line {text.count(chr(10), 0, start) + 1}: possible secret ({kind})")
        print("nothing rendered; remove the value from the Markdown first")
        return 1

    browser = find_browser()
    if not browser:
        print("ERROR   no Chrome, Chromium or Edge found, so the PDF was not created. Install one of them or set "
              "PROJECT_DOCS_BROWSER to the path of the browser. The Markdown file is complete without the PDF.")
        return 2
    scratch = Path(scratch_dir(browser))
    try:
        sources = re.findall(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", split_frontmatter(text)[1], re.S | re.M)
        diagrams = render_diagrams(sources, browser, scratch) if sources else []
        # The table of contents needs page numbers, which are known only after printing: print, read, print again.
        pages: dict[str, int] = {}
        for _ in range(3):
            pdf = print_pdf(build_html(text, diagrams, pages), browser, scratch)
            numbers, count = heading_pages(pdf)
            if not numbers or numbers == pages:
                break
            pages = numbers
        output = guide.with_suffix(".pdf")
        output.write_bytes(pdf)
        print(f"written: {output} ({count or '?'} pages, table of contents {'with' if pages else 'without'} page numbers)")
        if text.count(PLACEHOLDER):
            print(f"marked as a draft: {text.count(PLACEHOLDER)} place(s) left for the author ({PLACEHOLDER})")
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"ERROR   {error}")
        return 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
