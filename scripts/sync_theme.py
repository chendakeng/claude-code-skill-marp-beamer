"""Keep the copies of beamer.css in step with the skill's theme, the one file that is edited.

The editor extension loads a theme only from inside the folder that is open, so every project
needs its own copy. Nobody has to remember this script: build_deck.py refreshes the copies above
the deck it builds, and the post-commit hook of ~/.agents refreshes all of them when the theme changes.

    current      same rules as the skill's theme (comments and spacing are ignored)
    outdated     an earlier release, unchanged to the letter, so it can be replaced
    customized   has rules of its own (an institution's colors, a different image width); never replaced

Usage (ds env):
    python sync_theme.py [root ...]            list (default roots: Coding and Nutstore Academic)
    python sync_theme.py --apply [root ...]    replace the outdated copies
    python sync_theme.py --setup <deck folder> give a deck folder its own .vscode/, so the deck exports
                                               correctly when only that folder or the file is open
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from check_deck import blank_comments

SKILL = Path(__file__).resolve().parent.parent
THEME = SKILL / "assets" / "beamer.css"
RELEASES = SKILL / "assets" / "theme_releases.txt"  # one hash per version ever handed out
HOME = Path.home()
SKIP = {".git", "node_modules", "renv", ".venv", "__pycache__"}


def default_roots():
    return [HOME / "Documents/Coding", *HOME.glob("Nutstore Files/*/*/DOCUMENTS/Academic")]


def digest(css):
    return hashlib.sha256(re.sub(r"\s+", "", re.sub(r"/\*.*?\*/", "", css, flags=re.S)).encode()).hexdigest()


def raw(css):
    return hashlib.sha256(css.replace("\r\n", "\n").encode()).hexdigest()


def releases():
    """Hashes of all versions handed out; the current one is added when it is new."""
    known = RELEASES.read_text().split() if RELEASES.exists() else []
    theme = THEME.read_text(encoding="utf-8")
    now = raw(theme)
    if now not in known:
        git = lambda *a: subprocess.run(["git", "-C", str(SKILL), *a], capture_output=True, text=True).stdout
        past = [raw(git("show", f"{c}:./assets/beamer.css")) for c in git("log", "--reverse", "--format=%H", "--", "assets/beamer.css").split()]
        known = list(dict.fromkeys(known + past + [now]))
        RELEASES.write_text("\n".join(known) + "\n")
    return digest(theme), set(known)


def state(css, now, known):
    s = css.read_text(encoding="utf-8")
    return "current" if digest(s) == now else "outdated" if raw(s) in known else "customized"


def replace(target):
    """Copy the theme in one step, so that no reader sees half a file."""
    tmp = target.with_name(f".{target.name}.{os.getpid()}")
    shutil.copyfile(THEME, tmp)
    os.replace(tmp, target)


def refresh_above(deck):
    """Update outdated copies in the .vscode folders above a deck; returns what was done."""
    now, known = releases()
    done = []
    for folder in deck.parents:
        css = folder / ".vscode/beamer.css"
        if css.is_file() and state(css, now, known) == "outdated":
            replace(css)
            done.append(f"theme updated: {css}")
        if (folder / ".git").exists():
            break
    return done


def copies(roots):
    seen = {THEME.resolve()}
    for root in roots:
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP]
            f = Path(d) / "beamer.css"
            if "beamer.css" in files and f.resolve() not in seen:
                seen.add(f.resolve())
                yield f


def setup(folder):
    if not folder.is_dir():
        raise SystemExit(f"no such folder: {folder}")
    target = folder / ".vscode"
    target.mkdir(exist_ok=True)
    css, settings = target / "beamer.css", target / "settings.json"
    if not css.exists():
        source = next((p / ".vscode/beamer.css" for p in folder.parents if (p / ".vscode/beamer.css").is_file()), THEME)
        shutil.copyfile(source, css)
        print(f"added {css} (from {source})")
    want = {"markdown.marp.themes": [".vscode/beamer.css"], "markdown.marp.html": "all"}
    if not settings.exists():
        settings.write_text(json.dumps(want, indent=2) + "\n", encoding="utf-8")
        print(f"added {settings}")
        return
    s = settings.read_text(encoding="utf-8")
    live = blank_comments(s)  # keys and braces inside comments do not count
    add = {k: v for k, v in want.items() if f'"{k}"' not in live}
    if add:  # insert after the first brace: the file may hold comments, so it is not re-serialized
        lines = "".join(f"\n  {json.dumps(k)}: {json.dumps(v)}," for k, v in add.items())
        at = live.find("{") + 1
        if not at:
            raise SystemExit(f"{settings} is not a settings file: no opening brace")
        head, rest = s[:at], s[at:]
        if not live[at:].strip().rstrip("}").strip():
            lines = lines.rstrip(",") + "\n"
        settings.write_text(head + lines + rest, encoding="utf-8")
        print(f"added to {settings}: {', '.join(add)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("roots", nargs="*", type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--setup", type=Path)
    args = ap.parse_args()
    if args.setup:
        return setup(args.setup.resolve())
    now, known = releases()
    for f in copies(args.roots or default_roots()):
        s = state(f, now, known)
        if s == "outdated" and args.apply:
            replace(f)
            s = "updated"
        print(f"{s:<11}{f}")


if __name__ == "__main__":
    main()
