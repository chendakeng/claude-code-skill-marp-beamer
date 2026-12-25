"""Keep the copies of beamer.css in step with the skill's theme.

The editor extension only loads a theme from inside the folder that is open, so every project
needs its own copy. This lists the copies and says which are safe to update:

    current      same rules as the skill's theme (comments and spacing are ignored)
    outdated     same rules as an earlier release: nothing of its own, so it can be replaced
    customized   has rules of its own (an institution's colors, a different image width);
                 never replaced here, compare by hand

Usage (ds env):
    python sync_theme.py [root ...]            list (default roots: Coding and Nutstore Academic)
    python sync_theme.py --apply [root ...]    replace the outdated copies
    python sync_theme.py --setup <deck folder> give a deck folder its own .vscode/, so the deck exports
                                               correctly when only that folder or the file is open; takes
                                               the theme of the nearest folder above, else the skill's
"""

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
THEME = SKILL / "assets" / "beamer.css"
HOME = Path.home()
ROOTS = [HOME / "Documents/Coding", *HOME.glob("Nutstore Files/*/*/DOCUMENTS/Academic")]
SKIP = {".git", "node_modules", "renv", ".venv", "__pycache__"}


def rules(css):
    return re.sub(r"\s+", "", re.sub(r"/\*.*?\*/", "", css, flags=re.S))


def releases():
    git = lambda *a: subprocess.run(["git", "-C", str(SKILL), *a], capture_output=True, text=True).stdout
    out = set()
    for c in git("log", "--format=%H", "--", "assets/beamer.css").split():
        out.add(rules(git("show", f"{c}:./assets/beamer.css")))
    return out


def copies(roots):
    for root in roots:
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP]
            if "beamer.css" in files:
                yield Path(d) / "beamer.css"


def setup(folder):
    target = folder / ".vscode"
    target.mkdir(exist_ok=True)
    css, settings = target / "beamer.css", target / "settings.json"
    if not css.exists():
        above = (p / ".vscode/beamer.css" for p in folder.parents)
        source = next((p for p in above if p.is_file()), THEME)
        shutil.copyfile(source, css)
        print(f"added {css} (from {source})")
    if not settings.exists():
        settings.write_text(json.dumps({"markdown.marp.themes": [".vscode/beamer.css"],
                                        "markdown.marp.html": "all"}, indent=2) + "\n", encoding="utf-8")
        print(f"added {settings}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("roots", nargs="*", type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--setup", type=Path)
    args = ap.parse_args()
    if args.setup:
        return setup(args.setup.resolve())
    now, old = rules(THEME.read_text(encoding="utf-8")), releases()
    for f in copies(args.roots or ROOTS):
        if f.resolve() == THEME:
            continue
        r = rules(f.read_text(encoding="utf-8"))
        state = "current" if r == now else "outdated" if r in old else "customized"
        if state == "outdated" and args.apply:
            shutil.copyfile(THEME, f)
            state = "updated"
        print(f"{state:<11}{f}")


if __name__ == "__main__":
    main()
