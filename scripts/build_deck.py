"""Build a deck for delivery: PDF and HTML beside the .md, checked.

The HTML is the version to present from: it alone carries the speaker notes (press `p` for the
presenter view). Its figures are embedded, so each of the two files works alone on any computer.

Usage (ds env):
    python build_deck.py deck.md [--theme-set beamer.css]

1. Outdated theme copies above the deck are brought up to date (sync_theme.py).
2. A missing figure stops the build, so a good PDF is never replaced by one without its figures.
3. Both files are built outside the deck's folder and written into place only if both succeeded.
   Never build in a temporary subfolder of the deck and move the result out: iCloud applies the
   later deletion of that subfolder to the moved file, and the PDF vanishes seconds after the build.
4. Every speaker note must be in the HTML; then check_deck.py's findings are printed.

Exit code 0: delivered, nothing flagged. 1: delivered, but look at the findings. 2: nothing written.
"""

import argparse
import base64
import html
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_deck
import sync_theme


def notes_in_source(text):
    """Comments that are speaker notes, not directives such as `_class: title`."""
    body = check_deck.FENCE.sub("", check_deck.split_deck(text)[1])
    body = re.sub(r"<style.*?</style>", "", body, flags=re.S)
    names = "class|header|footer|paginate|backgroundColor|backgroundImage|backgroundPosition|backgroundRepeat|backgroundSize|color|theme|style|headingDivider|lang|math|size|title|author|description|keywords|url|image|marp|transition"
    notes = []
    for c in re.findall(r"<!--(.*?)-->", body, flags=re.S):
        if c.strip() and not re.match(rf"\s*[_$]?(?:{names})\s*:", c) and not re.match(r"\s*(?:fit|prettier-ignore|markdownlint)\b.*$", c.strip()):
            notes.append(c.strip())
    return notes


def squeeze(s):
    return re.sub(r"\s+", "", html.unescape(re.sub(r"</?p>", "", s)))


def embed_figures(page, folder):
    """Local figures as data in the page itself, in <img> tags and in backgrounds."""
    def data(path):
        f = folder / unquote(re.split(r"[?#]", html.unescape(path))[0])
        kind = mimetypes.guess_type(f.name)[0] or ""
        if re.match(r"[a-z][a-z0-9+.-]*:|//|#", path, re.I) or not kind.startswith("image/") or not f.is_file():
            return None
        return f"data:{kind};base64,{base64.b64encode(f.read_bytes()).decode()}"

    def swap(m):
        d = data(m[2])
        return m[1] + d + m[3] if d else m[0]

    page = re.sub(r'(<img\b[^>]*?\ssrc=")([^"]+)(")', swap, page)
    return re.sub(r"""(url\((?:&quot;|&#39;|["'])?)([^"'()&]+(?:&amp;[^"'()&]*)*)((?:&quot;|&#39;|["'])?\))""", swap, page)


def build(deck, theme, ext, out):
    cmd = ["marp", "--no-stdin", str(deck), "--html", "--allow-local-files", *(["--pdf"] if ext == "pdf" else []), "-o", str(out), "--theme-set", str(theme)]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=deck.parent)
    if r.returncode or not out.exists() or not out.stat().st_size:
        return r.stderr.strip()[-1500:] or "no output"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck", type=Path)
    ap.add_argument("--theme-set", type=Path)
    args = ap.parse_args()

    def stop(why):
        print(f"NOT BUILT: {why}")
        sys.exit(2)

    if not args.deck.is_file():
        stop(f"no such deck: {args.deck}")
    deck = args.deck.resolve()
    for line in sync_theme.refresh_above(deck):
        print(line)
    theme = args.theme_set.resolve() if args.theme_set else check_deck.nearest_theme(deck)
    if not theme or not theme.is_file():
        stop("no .vscode/beamer.css above the deck: run sync_theme.py --setup <deck folder>")
    text = check_deck.read(deck)
    missing = check_deck.missing_figures(deck, text)
    if missing:
        stop("figures not found:\n  " + "\n  ".join(missing))

    if not os.access(deck.parent, os.W_OK):
        stop(f"cannot write in {deck.parent}")
    with tempfile.TemporaryDirectory(prefix="marp_build_") as tmp:
        made = {}
        for ext in ("pdf", "html"):
            made[ext] = Path(tmp) / f"{deck.stem}.{ext}"
            error = build(deck, theme, ext, made[ext])
            if error:
                stop(f"{ext}: {error}")
        page = embed_figures(made["html"].read_text(encoding="utf-8"), deck.parent)
        made["html"].write_text(page, encoding="utf-8")
        for ext, f in made.items():
            size = f.stat().st_size / 1e6
            shutil.copyfile(f, deck.with_suffix(f".{ext}"))
            print(f"built {deck.stem}.{ext} ({size:.1f} MB)")

    notes = notes_in_source(text)
    shown = squeeze("".join(re.findall(r'<div class="bespoke-marp-note"[^>]*>(.*?)</div>', page, flags=re.S)))
    lost = [n for n in notes if squeeze(n) not in shown]
    print(f"speaker notes in the HTML: {len(notes) - len(lost)} of {len(notes)}")
    findings = [f"notes: missing from the HTML: {n[:80]!r}" for n in lost] + check_deck.check(deck, theme)
    print("\n".join(findings) if findings else "OK: source, figures, editor settings, links and every slide")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
