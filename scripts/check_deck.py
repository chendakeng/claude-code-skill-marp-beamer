"""Check a Marp deck for empty slides, in the source and in the rendered pages.

Marp turns two slide separators with nothing between them into an empty page, and
an empty page still shows the header and footer carried over from the slide before,
so it is easy to miss on a contact sheet. This script catches it two ways:

1. Source: any pair of `---` separators with only blank lines, HTML comments or
   directive comments (`<!-- header: ... -->`) between them.
2. Render: pages whose body (between header bar and footer) has almost no ink.
   Section dividers and title slides pass; a page with only a header does not.

It also checks what the author's own export will use. VS Code and Positron read the
`.vscode/` of the folder that is open, which may be any folder above the deck:

3. Editor: in every `.vscode/settings.json` above the deck, `markdown.marp.html` must be
   "all" (other values strip inline styles) and the listed themes must exist and define
   the classes the deck uses, unless the deck's own style block defines them.

4. Overflow: text or figures that run past the slide edge or under the footer. Marp cuts
   them off without a word. Measured in Chrome, not judged from pixels.

Usage (run with the ds env, which has Pillow and NumPy):
    python check_deck.py deck.md --theme-set path/to/beamer.css
    python check_deck.py deck.md --source-only          # no browser: checks 1 and 3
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

COMMENT = re.compile(r"<!--.*?-->", re.S)


def source_check(text):
    # Drop the front matter, then split on separator lines
    body = text.split("\n---\n", 1)[1] if text.startswith("---") else text
    slides = re.split(r"^---[ \t]*$", body, flags=re.M)
    flagged = []
    for i, s in enumerate(slides, start=1):
        if not COMMENT.sub("", s).strip():
            flagged.append(i)
    return flagged


HTML_SETTING = re.compile(r'("markdown\.marp\.html"\s*:\s*)("[^"]*"|\w+)')
THEMES = re.compile(r'"markdown\.marp\.themes"\s*:\s*\[(.*?)\]', re.S)
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def editor_check(deck, text, fix):
    """Problems the editor's preview or export would have, for each folder that could be open."""
    used = set()
    for m in re.finditer(r"<!--\s*_?class:\s*(.*?)\s*-->", text):
        used |= set(re.findall(r"[\w-]+", m[1]))
    divs = {c for m in re.finditer(r'<[a-z]+ [^>]*class="([^"]+)"', text) for c in m[1].split()}
    front = text.split("\n---\n", 1)[0] if text.startswith("---") else ""
    own = front + "".join(re.findall(r"<style.*?</style>", text, flags=re.S))
    defined = lambda css: set(re.findall(r"section\.([\w-]+)", CSS_COMMENT.sub("", css)))
    problems, found = [], False
    for folder in deck.parents:
        settings = folder / ".vscode" / "settings.json"
        if settings.is_file():
            s = settings.read_text(encoding="utf-8")
            html, themes = HTML_SETTING.search(s), THEMES.search(s)
            if html or themes:
                found = True
            if html and html[2] != '"all"':
                if fix:
                    settings.write_text(HTML_SETTING.sub(r'\1"all"', s), encoding="utf-8")
                    print(f"fixed: {settings}: markdown.marp.html is now \"all\"")
                else:
                    problems.append(f'{settings}: markdown.marp.html is {html[2]}, must be "all" (inline styles are stripped)')
            for rel in re.findall(r'"([^"]+)"', themes[1]) if themes else []:
                if rel.startswith("http"):
                    continue
                css = folder / rel
                if not css.is_file():
                    problems.append(f"{settings}: theme {rel} does not exist")
                    continue
                theme = CSS_COMMENT.sub("", css.read_text(encoding="utf-8"))
                missing = sorted(used - defined(theme) - defined(own))
                missing += sorted(c for c in divs if not re.search(rf"\.{re.escape(c)}(?![\w-])", theme + own))
                if missing:
                    problems.append(f"{css}: lacks classes the deck uses: {', '.join(missing)} (old copy of the theme?)")
        if (folder / ".git").exists():
            break
    if not found:
        problems.append("no .vscode/settings.json with Marp settings above the deck: the editor will not find the theme")
    return problems


def render_check(deck, theme, threshold):
    from PIL import Image
    import numpy as np

    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["marp", "--no-stdin", str(deck), "--allow-local-files", "--images", "png",
               "--html", "-o", str(Path(tmp) / "p.png")]
        if theme:
            cmd[3:3] = ["--theme-set", str(theme)]
        subprocess.run(cmd, check=True, capture_output=True, cwd=deck.parent)
        flagged = []
        for f in sorted(Path(tmp).glob("p.*.png")):
            a = np.asarray(Image.open(f).convert("L"))
            h = a.shape[0]
            # Body band: below the header bar, above the footer
            ink = (a[int(h * 0.09):int(h * 0.93)] < 200).mean()
            if ink < threshold:
                flagged.append((int(f.stem.split(".")[-1]), round(float(ink), 4)))
        return flagged


CHROME = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          "/Applications/Chromium.app/Contents/MacOS/Chromium",
          "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
MEASURE = """<script>addEventListener("load", async () => {
  await document.fonts.ready;
  const r = [];
  document.querySelectorAll("section[id], section[data-marpit-pagination]").forEach((s, i) => {
    if (s.dataset.marpitAdvancedBackground && s.dataset.marpitAdvancedBackground !== "content") return;
    const b = s.getBoundingClientRect(), k = b.height / s.offsetHeight || 1;
    const f = s.querySelector(":scope > footer"), foot = f ? f.getBoundingClientRect().top : b.bottom;
    let down = 0, right = 0, what = "";
    s.querySelectorAll("*").forEach(e => {
      // Each slide is itself inside an <svg>; only drawings within the slide are skipped
      const box = e.closest("header, footer, svg, mjx-container");
      if (box && s.contains(box) && box !== e) return;
      if (e.matches("header, footer")) return;
      const c = getComputedStyle(e);
      if (c.position === "absolute" || c.position === "fixed" || c.display === "none") return;
      const q = e.getBoundingClientRect();
      if (!q.height || !q.width) return;
      if ((q.bottom - foot) / k > down) { down = (q.bottom - foot) / k; what = e.textContent.trim().slice(-40) || e.tagName; }
      right = Math.max(right, (q.right - b.right) / k);
    });
    r.push([i + 1, Math.round(down), Math.round(right), what]);
  });
  const p = document.createElement("pre"); p.id = "overflow-report";
  p.textContent = encodeURIComponent(JSON.stringify(r)); document.body.append(p);
});</script>"""


def overflow_check(deck, theme, tolerance):
    """Slides whose content runs past the footer or the right edge, by more than `tolerance` px."""
    chrome = os.environ.get("CHROME_PATH") or next((c for c in CHROME if Path(c).exists()), None)
    if not chrome:
        return None
    # The page sits beside the deck so that relative image paths resolve
    with tempfile.NamedTemporaryFile("w", suffix=".html", prefix=".check_", dir=deck.parent, delete=False) as t:
        page = Path(t.name)
    try:
        cmd = ["marp", "--no-stdin", str(deck), "--html", "--allow-local-files", "--template", "bare", "-o", str(page)]
        if theme:
            cmd[3:3] = ["--theme-set", str(theme)]  # after the deck: the option takes every path that follows
        subprocess.run(cmd, check=True, capture_output=True, cwd=deck.parent)
        html = page.read_text(encoding="utf-8")
        page.write_text(html.replace("</body>", MEASURE + "</body>"), encoding="utf-8")
        with tempfile.TemporaryDirectory() as profile:
            dom = subprocess.run([chrome, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}",
                                  "--allow-file-access-from-files", "--virtual-time-budget=15000",
                                  "--window-size=1280,720", "--dump-dom", page.as_uri()],
                                 capture_output=True, text=True, timeout=120).stdout
    finally:
        page.unlink(missing_ok=True)
    m = re.search(r'id="overflow-report">([^<]*)<', dom)
    if not m:
        return None
    from urllib.parse import unquote
    return [r for r in json.loads(unquote(m[1])) if r[1] > tolerance or r[2] > tolerance]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck", type=Path)
    ap.add_argument("--theme-set", type=Path)
    ap.add_argument("--source-only", action="store_true")
    ap.add_argument("--fix-settings", action="store_true", help='set markdown.marp.html to "all" where it is not')
    ap.add_argument("--tolerance", type=int, default=2, help="overflow in px that is still accepted")
    ap.add_argument("--threshold", type=float, default=0.004)
    args = ap.parse_args()
    deck = args.deck.resolve()

    bad = False
    text = deck.read_text(encoding="utf-8")
    for p in editor_check(deck, text, args.fix_settings):
        print(f"editor: {p}")
        bad = True
    empty = source_check(text)
    for i in empty:
        print(f"source: slide {i} is empty (two separators with nothing between)")
    bad = bad or bool(empty)

    if not args.source_only:
        for page, ink in render_check(deck, args.theme_set and args.theme_set.resolve(), args.threshold):
            print(f"render: page {page} body is nearly blank (ink {ink})")
            bad = True

        cut = overflow_check(deck, args.theme_set and args.theme_set.resolve(), args.tolerance)
        if cut is None:
            print("overflow: NOT CHECKED (Chrome not found, or the page did not load)")
            bad = True
        for page, down, right, what in cut or []:
            print(f"overflow: page {page} runs {down} px past the footer, {right} px past the right edge: ...{what!r}")
            bad = True

    if not bad:
        print("OK (source and editor settings only)" if args.source_only else "OK: no empty or overflowing slides; editor settings and themes fit the deck")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
