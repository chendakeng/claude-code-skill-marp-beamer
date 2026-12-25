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

Usage (run with the ds env, which has Pillow and NumPy):
    python check_deck.py deck.md --theme-set path/to/beamer.css
    python check_deck.py deck.md --source-only
    python check_deck.py deck.md --source-only --fix-settings

Exit code 1 if anything is flagged, so it can gate a build.
"""

import argparse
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
                missing = sorted(used - defined(css.read_text(encoding="utf-8")) - defined(own))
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
               "-o", str(Path(tmp) / "p.png")]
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck", type=Path)
    ap.add_argument("--theme-set", type=Path)
    ap.add_argument("--source-only", action="store_true")
    ap.add_argument("--fix-settings", action="store_true", help='set markdown.marp.html to "all" where it is not')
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

    if not bad:
        print("OK: no empty slides; editor settings and themes fit the deck")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
