"""Check a Marp deck for empty slides, in the source and in the rendered pages.

Marp turns two slide separators with nothing between them into an empty page, and
an empty page still shows the header and footer carried over from the slide before,
so it is easy to miss on a contact sheet. This script catches it two ways:

1. Source: any pair of `---` separators with only blank lines, HTML comments or
   directive comments (`<!-- header: ... -->`) between them.
2. Render: pages whose body (between header bar and footer) has almost no ink.
   Section dividers and title slides pass; a page with only a header does not.

Usage (run with the ds env, which has Pillow and NumPy):
    python check_deck.py deck.md --theme-set path/to/beamer.css
    python check_deck.py deck.md --source-only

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
    ap.add_argument("--threshold", type=float, default=0.004)
    args = ap.parse_args()
    deck = args.deck.resolve()

    bad = False
    empty = source_check(deck.read_text(encoding="utf-8"))
    for i in empty:
        print(f"source: slide {i} is empty (two separators with nothing between)")
    bad |= bool(empty)

    if not args.source_only:
        for page, ink in render_check(deck, args.theme_set and args.theme_set.resolve(), args.threshold):
            print(f"render: page {page} body is nearly blank (ink {ink})")
            bad = True

    if not bad:
        print("OK: no empty slides")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
