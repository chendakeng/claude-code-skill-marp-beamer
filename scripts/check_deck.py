"""Check a Marp deck: what Marp and the editor extension break without a word.

Source
  - front matter that is not valid YAML (Marp then drops all of it) or lacks `marp: true`
  - notes that start like a setting, such as `title: ...` (Marp takes them as one, and the note is gone)
  - two `---` with nothing between them (an empty page that still shows header and footer)
  - figures whose file does not exist
Editor: VS Code and Positron read the `.vscode/` of the folder that is open, which may be any
folder above the deck. In each of them:
  - `markdown.marp.html` must be "all" (any other value strips inline styles)
  - the listed themes must exist and define the classes the deck uses, unless the deck does
Render, measured in Chrome
  - content past the footer or the right edge, or cut off inside a table or box
  - slides with nothing on them, figures that did not load
Links between slides (`#N` is an absolute slide number, so one added slide shifts every later target)
  - links to a slide that does not exist
  - in a deck whose appendix titles start with A1, A2, ...: a link that names a label but opens another
    slide, a label used twice, an appendix slide missing from the `.toc` page, a ↩ that misses that page

Usage (ds env):
    python check_deck.py deck.md [--theme-set beamer.css]   # theme: nearest .vscode/beamer.css
    python check_deck.py deck.md --source-only              # no browser
    python check_deck.py deck.md --source-only --fix-settings

Exit code 1 if anything is flagged, so it can gate a build.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

import yaml

COMMENT = re.compile(r"<!--.*?-->", re.S)
FENCE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.S | re.M)
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
HTML_SETTING = re.compile(r'("markdown\.marp\.html"\s*:\s*)("[^"]*"|\w+)')
THEMES = re.compile(r'"markdown\.marp\.themes"\s*:\s*\[(.*?)\]', re.S)
JSON_COMMENT = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.S)
SETTINGS_ONLY_IN_FRONT = "title|description|author|keywords|url|image|theme|style|lang|math|size|marp|headingDivider"
CHROME = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Chromium.app/Contents/MacOS/Chromium",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]


def read(path):
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def blank_comments(jsonc):
    """The settings text with comments turned into spaces, so that positions stay the same."""
    return JSON_COMMENT.sub(lambda m: m[0] if m[0].startswith('"') else re.sub(r"[^\n]", " ", m[0]), jsonc)


def front_problems(text):
    front, body = split_deck(text)
    out = []
    try:
        data = yaml.load(front, Loader=yaml.BaseLoader) if front else {}
        if not isinstance(data, dict):
            raise yaml.YAMLError("not a list of settings")
        if data.get("marp") != "true":
            out.append("front matter: `marp: true` is missing, so the editor will not treat the file as slides")
    except yaml.YAMLError as e:
        out.append(f"front matter: not valid YAML, Marp ignores all of it: {' '.join(str(e).split())[:160]}")
    for m in re.finditer(rf"<!--\s*((?:{SETTINGS_ONLY_IN_FRONT})\s*:.*?)-->", FENCE.sub("", body), re.S):
        out.append(f"notes: Marp reads this comment as a setting, not a note; start it differently: {' '.join(m[1].split())[:70]!r}")
    return out


def split_deck(text):
    """Front matter and body."""
    m = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*\n", text, re.S)
    return (m[1], text[m.end():]) if m else ("", text)


def nearest_theme(deck):
    return next((p / ".vscode/beamer.css" for p in deck.parents if (p / ".vscode/beamer.css").is_file()), None)


def empty_slides(text):
    body = FENCE.sub("code", split_deck(text)[1])
    return [i for i, s in enumerate(re.split(r"^---[ \t]*$", body, flags=re.M), 1) if not COMMENT.sub("", s).strip()]


def missing_figures(deck, text):
    body = COMMENT.sub("", FENCE.sub("", text))
    paths = re.findall(r"!\[[^\]]*\]\(\s*<([^>]+)>", body)
    paths += re.findall(r"!\[[^\]]*\]\(\s*([^<)\s](?:[^()\s]|\([^()]*\))*)", body)
    paths += re.findall(r"""<(?:img|video|source)\b[^>]*?\bsrc=["']([^"']+)""", body)
    paths += re.findall(r"""url\(\s*["']?([^"')]+)""", CSS_COMMENT.sub("", body))
    out = []
    for p in dict.fromkeys(paths):
        if re.match(r"[a-z][a-z0-9+.-]*:|//|#", p, re.I):
            continue
        name = unquote(re.split(r"[?#]", p)[0])
        if not (deck.parent / name).exists():
            out.append(p)
    return out


def editor_check(deck, text, fix=False):
    """Problems the editor's preview or export would have, for each folder that could be open."""
    plain = FENCE.sub("", text)
    front, body = split_deck(plain)
    used = set()
    for m in re.finditer(r"<!--\s*_?class:\s*(.*?)\s*-->", body):
        used |= set(re.findall(r"[\w-]+", m[1]))
    m = re.search(r"^class:\s*(.+)$", front, re.M)
    used |= set(re.findall(r"[\w-]+", m[1])) if m else set()
    divs = {c for m in re.finditer(r"""<[a-z]+\b[^>]*?\bclass=["']([^"']+)""", COMMENT.sub("", body)) for c in m[1].split()}
    own = CSS_COMMENT.sub("", front + "".join(re.findall(r"<style.*?</style>", body, flags=re.S)))
    has = lambda css, c: re.search(rf"\.{re.escape(c)}(?![\w-])", css)
    problems, found = [], False
    for folder in deck.parents:
        settings = folder / ".vscode" / "settings.json"
        if settings.is_file():
            s = read(settings)
            live = blank_comments(s)
            html, themes = HTML_SETTING.search(live), THEMES.search(live)
            found |= bool(html or themes)
            if html and html[2] != '"all"':
                if fix:
                    settings.write_text(s[:html.start(2)] + '"all"' + s[html.end(2):], encoding="utf-8")
                    print(f'fixed: {settings}: markdown.marp.html is now "all"')
                else:
                    problems.append(f'{settings}: markdown.marp.html is {html[2]}, must be "all" (inline styles are stripped)')
            if themes and not html:
                problems.append(f'{settings}: markdown.marp.html is not set here, should be "all": run sync_theme.py --setup {folder}')
            for rel in re.findall(r'"([^"]+)"', themes[1]) if themes else []:
                if rel.startswith("http"):
                    continue
                if not (folder / rel).is_file():
                    problems.append(f"{settings}: theme {rel} does not exist")
                    continue
                css = CSS_COMMENT.sub("", read(folder / rel)) + own
                missing = sorted(c for c in used | divs if not has(css, c))
                if missing:
                    problems.append(f"{folder / rel}: classes the deck uses are not defined: {', '.join(missing)}")
        if (folder / ".git").exists():
            break
    if not found:
        problems.append("no .vscode/settings.json with Marp settings above the deck: run sync_theme.py --setup <deck folder>")
    return problems


MEASURE = """<script>addEventListener("load", async () => {
  await document.fonts.ready;
  const r = [];
  document.querySelectorAll("section[id], section[data-marpit-pagination]").forEach(s => {
    const layer = s.dataset.marpitAdvancedBackground;
    if (layer && layer !== "content") return;
    const b = s.getBoundingClientRect(), k = b.height / s.offsetHeight || 1;
    const f = s.querySelector(":scope > footer"), foot = f ? f.getBoundingClientRect().top : b.bottom;
    let down = 0, right = 0, what = "", filled = !!layer;
    s.querySelectorAll("*").forEach(e => {
      // Each slide is itself inside an <svg>; only drawings within the slide are skipped
      const box = e.closest("header, footer, svg, mjx-container");
      if (box && s.contains(box) && box !== e) return;
      if (e.matches("header, footer, style, script")) return;
      const c = getComputedStyle(e), q = e.getBoundingClientRect();
      if (c.display === "none" || !q.height || !q.width) return;
      if (e.matches("img, svg, video, canvas, iframe, mjx-container, table") || c.backgroundImage !== "none"
          || [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) filled = true;
      // Placed by hand: may sit on the footer, but not outside the slide
      if (c.position === "absolute" || c.position === "fixed" || e.parentElement.closest("[data-placed]")) {
        e.dataset.placed = "";
        if (e.textContent.trim() || e.matches("img")) {
          if ((q.bottom - b.bottom) / k > down) { down = (q.bottom - b.bottom) / k; what = e.textContent.trim().slice(-40) || e.tagName; }
          right = Math.max(right, (q.right - b.right) / k);
        }
        return;
      }
      // A table or box squeezed by the slide hides its own last rows
      if (c.overflowY === "hidden" && e.scrollHeight - e.clientHeight > Math.max(down, 2)) {
        down = e.scrollHeight - e.clientHeight; what = `inside <${e.tagName.toLowerCase()}>: ` + e.textContent.trim().slice(-40); }
      if ((q.bottom - foot) / k > down) { down = (q.bottom - foot) / k; what = e.textContent.trim().slice(-40) || e.tagName; }
      right = Math.max(right, (q.right - b.right) / k);
    });
    if ([...s.childNodes].some(n => n.nodeType === 3 && n.data.trim())) filled = true;
    if (getComputedStyle(s).backgroundImage !== "none") filled = true;
    const broken = [...s.querySelectorAll("img")].filter(i => i.complete && !i.naturalWidth).map(i => i.getAttribute("src"));
    const links = [...s.querySelectorAll('a[href^="#"]')].map(a => (
      { text: a.textContent.trim(), to: a.getAttribute("href").slice(1), back: a.matches(".back-to-toc"), toc: !!a.closest(".toc") }));
    const title = [...s.querySelectorAll("h1, h2, h3")].map(h => h.textContent.trim()).find(Boolean) || "";
    r.push({ links, title, toc: !!s.querySelector(".toc"), page: r.length + 1, down: Math.round(down), right: Math.round(right), what, filled, broken });
  });
  const p = document.createElement("pre"); p.id = "deck-report";
  p.textContent = encodeURIComponent(JSON.stringify(r)); document.body.append(p);
});</script>"""


def measure(deck, theme):
    """One record per slide, or a string that says why the deck could not be measured."""
    chrome = os.environ.get("CHROME_PATH") or next((c for c in CHROME if Path(c).exists()), None)
    if not chrome:
        return "Chrome not found"
    # The page sits beside the deck so that relative figure paths resolve
    try:
        fd, name = tempfile.mkstemp(suffix=".html", prefix=".check_", dir=deck.parent)
    except OSError as e:
        return f"cannot write in the deck's folder: {e.strerror}"
    os.close(fd)
    page = Path(name)
    try:
        # The theme comes after the deck: --theme-set takes every path that follows it
        cmd = ["marp", "--no-stdin", str(deck), "--html", "--allow-local-files", "--template", "bare", "-o", str(page)]
        r = subprocess.run(cmd + (["--theme-set", str(theme)] if theme else []), capture_output=True, text=True, cwd=deck.parent)
        html = page.read_text(encoding="utf-8")
        if r.returncode or not html:
            return "marp failed: " + r.stderr.strip()[-300:]
        head, _, tail = html.rpartition("</body>")
        page.write_text(head + MEASURE + "</body>" + tail, encoding="utf-8")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            dom = subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                                  "--virtual-time-budget=15000", "--window-size=1280,720", "--dump-dom", page.as_uri()],
                                 capture_output=True, text=True, timeout=180).stdout
    except subprocess.TimeoutExpired:
        return "Chrome did not finish in 180 s"
    finally:
        page.unlink(missing_ok=True)
    m = re.search(r'id="deck-report">([^<]*)<', dom)
    return json.loads(unquote(m[1])) if m else "the page did not load in Chrome"


def link_problems(slides):
    """Links between slides that open the wrong one. Labels are read from titles such as "A3. ..."."""
    out, labels = [], {}
    for s in slides:
        m = re.match(r"(A\d{1,3})(?=[.:：．、\s]|$)", s["title"])
        if not m:
            continue
        if m[1] in labels and not re.search(r"\bcont|续", s["title"], re.I):
            out.append(f"links: {m[1]} is the title of pages {labels[m[1]][0]} and {s['page']}")
        labels.setdefault(m[1], []).append(s["page"])
    contents = [s["page"] for s in slides if s["toc"]]
    listed = set()
    for s in slides:
        for a in s["links"]:
            if not a["to"].isdigit():
                continue
            to, where = int(a["to"]), f"links: page {s['page']}: {a['text'][:50]!r}"
            if not 1 <= to <= len(slides):
                out.append(f"{where} opens slide {to}, which does not exist")
                continue
            if a["toc"]:
                listed.add(to)
            if a["back"] and contents and to not in contents:
                out.append(f"{where} opens slide {to}, the contents page is {contents[0]}")
            named = re.findall(r"(?<!\w)A\d{1,3}(?!\w)", a["text"]) if labels else []
            if named and not any(to in labels.get(n, []) for n in named):
                at = ", ".join(f"{n} is {'page ' + str(labels[n][0]) if n in labels else 'not in the deck'}" for n in named)
                out.append(f"{where} opens slide {to}, but {at}")
    if contents:
        out += [f"links: {n} (page {p[0]}) is not on the contents page" for n, p in labels.items() if not listed & set(p)]
    return out


def check(deck, theme=None, source_only=False, fix=False, tolerance=2):
    """All problems as a list of lines."""
    text = read(deck)
    theme = theme or nearest_theme(deck)
    out = front_problems(text)
    out += [f"source: slide {i} is empty (two separators with nothing between)" for i in empty_slides(text)]
    out += [f"figure: file not found: {p}" for p in missing_figures(deck, text)]
    out += [f"editor: {p}" for p in editor_check(deck, text, fix)]
    if source_only:
        return out
    slides = measure(deck, theme)
    if isinstance(slides, str):
        return out + [f"render: NOT CHECKED: {slides}"]
    if not slides:
        return out + ["render: NOT CHECKED: no slides found in the page"]
    for s in slides:
        if s["down"] > tolerance or s["right"] > tolerance:
            out.append(f"overflow: page {s['page']} loses {s['down']} px at the bottom, {s['right']} px at the right: ...{' '.join(s['what'].split())!r}")
        if not s["filled"]:
            out.append(f"render: page {s['page']} has nothing on it")
        out += [f"figure: page {s['page']}: did not load: {b}" for b in s["broken"]]
    return out + link_problems(slides)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck", type=Path)
    ap.add_argument("--theme-set", type=Path)
    ap.add_argument("--source-only", action="store_true")
    ap.add_argument("--fix-settings", action="store_true", help='set markdown.marp.html to "all" where it is not')
    ap.add_argument("--tolerance", type=int, default=2, help="overflow in px that is still accepted")
    args = ap.parse_args()
    if not args.deck.is_file():
        sys.exit(f"no such deck: {args.deck}")
    problems = check(args.deck.resolve(), args.theme_set and args.theme_set.resolve(), args.source_only, args.fix_settings, args.tolerance)
    print("\n".join(problems) if problems else "OK (source and editor settings)" if args.source_only else "OK: source, figures, editor settings, links and every slide")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
