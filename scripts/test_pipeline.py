"""Tests of the Marp scripts: one small deck per failure that has happened or could.

Run after any change to the theme or the scripts, and after an update of marp or of the editor extension:
    python test_pipeline.py            all tests, about half a minute
Everything happens in a temporary folder.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sync_theme

THEME = sync_theme.THEME
FRONT = "---\nmarp: true\ntheme: beamer\nlang: en-US\nmath: mathjax\npaginate: true\nfooter: '**A** **B** **C**'\n---\n\n"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63fccfc0500f0004850180a3a5a3d40000000049454e44ae426082")


class Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="marp 测试 ")).resolve()  # a space and Chinese in the path, as in Nutstore
        (self.root / ".git").mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            sync_theme.setup(self.root)
        self.dir = self.root / "class 1"
        (self.dir / "assets").mkdir(parents=True)
        (self.dir / "assets/dot.png").write_bytes(PNG)

    def tearDown(self):
        shutil.rmtree(self.root)

    def deck(self, body, front=FRONT, name="slide_导论.md"):
        f = self.dir / name
        f.write_text(front + body, encoding="utf-8")
        return f

    def run_py(self, script, *args):
        r = subprocess.run([sys.executable, str(HERE / script), *map(str, args)], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def check(self, body, **k):
        return self.run_py("check_deck.py", self.deck(body, **k))

    def flagged(self, body, word, **k):
        code, out = self.check(body, **k)
        self.assertEqual(code, 1, out)
        self.assertIn(word, out)

    def clean(self, body, **k):
        code, out = self.check(body, **k)
        self.assertEqual(code, 0, out)


class Check(Case):
    def test_good_deck(self):
        self.clean("# Title\n\n---\n\n## One\n\n![w:100](assets/dot.png)\n\n$x^2$\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n<!-- a note -->\n")

    def test_thanks_slide_is_not_empty(self):
        self.clean("## One\n\ntext\n\n---\n\n<!-- _class: vcenter -->\n\n# Thanks!\n")

    def test_empty_slide(self):
        self.flagged("## One\n\n---\n\n<!-- header: 'x' -->\n\n---\n\n## Two\n", "slide 2 is empty")

    def test_rule_inside_code_is_not_a_slide(self):
        self.clean("## Code\n\n```yaml\n---\n\n---\n```\n")

    def test_overflow(self):
        self.flagged("## Long\n\n" + "- item\n" * 30, "overflow: page 1")

    def test_table_that_hides_its_rows(self):
        self.flagged("## T\n\n" + "text\n\n" * 6 + "| a | b |\n|---|---|\n" + "| 1 | 2 |\n" * 14, "overflow: page 1")

    def test_missing_figure(self):
        self.flagged("## F\n\n![w:200](assets/none.png)\n", "file not found: assets/none.png")

    def test_figure_names_with_space_and_brackets(self):
        (self.dir / "assets/图 (1).png").write_bytes(PNG)
        self.clean("## F\n\n![w:200](<assets/图 (1).png>)\n\n![w:100](assets/%E5%9B%BE%20(1).png)\n")

    def test_undefined_class(self):
        self.flagged("<!-- _class: huge-table -->\n\n## F\n\ntext\n", "huge-table")

    def test_class_defined_in_deck(self):
        self.clean("<!-- _class: huge-table -->\n\n<style scoped>section.huge-table { color: red; }</style>\n\n## F\n\ntext\n")

    def test_windows_line_ends_and_bom(self):
        f = self.dir / "crlf.md"
        f.write_bytes(b"\xef\xbb\xbf" + (FRONT + "## One\n\ntext\n\n---\n\n## Two\n\ntext\n").replace("\n", "\r\n").encode())
        code, out = self.run_py("check_deck.py", f)
        self.assertEqual(code, 0, out)

    def test_wrong_html_setting_found_and_fixed(self):
        s = self.root / ".vscode/settings.json"
        s.write_text('{\n  // mine\n  "editor.wordWrap": "on",\n  "markdown.marp.themes": [".vscode/beamer.css"],\n  "markdown.marp.html": true\n}\n')
        self.flagged("## One\n\ntext\n", 'must be "all"')
        self.run_py("check_deck.py", self.dir / "slide_导论.md", "--source-only", "--fix-settings")
        self.assertIn('"markdown.marp.html": "all"', s.read_text())
        self.assertIn("// mine", s.read_text())
        self.clean("## One\n\ntext\n")

    def test_setting_in_a_comment_does_not_count(self):
        (self.root / ".vscode/settings.json").write_text('{\n  // "markdown.marp.html": "all",\n  // "markdown.marp.themes": [".vscode/beamer.css"]\n}\n')
        self.flagged("## One\n\ntext\n", "no .vscode/settings.json with Marp settings")

    def test_hand_placed_text_off_the_slide(self):
        self.flagged('## One\n\n<div style="position:absolute; right:20px; bottom:-40px; width:300px">off the slide</div>\n', "overflow: page 1")
        self.clean('## One\n\ntext\n\n<a href="#1" style="position:absolute; bottom:1.8rem; left:1.5rem">back</a>\n')

    def test_note_that_marp_takes_for_a_setting(self):
        self.flagged("## One\n\ntext\n\n<!-- title: remember this -->\n", "reads this comment as a setting")

    def test_broken_front_matter(self):
        self.flagged("## One\n\ntext\n", "not valid YAML", front=FRONT.replace("**C**'", "**C**"))

    def test_columns(self):
        self.clean('## One\n\n<div class="cols">\n<div>\n\n- a\n\n</div>\n<div>\n\n- b\n\n</div>\n</div>\n')

    def test_example_deck(self):
        self.clean((sync_theme.SKILL / "assets/example_deck.md").read_text(encoding="utf-8"), front="")

    def test_links_after_a_slide_was_added(self):
        example = (sync_theme.SKILL / "assets/example_deck.md").read_text(encoding="utf-8")
        shifted = example.replace("\n---\n\n<!-- header: 'Cards' -->", "\n---\n\n## New\n\ntext\n\n---\n\n<!-- header: 'Cards' -->")
        self.assertNotEqual(example, shifted)
        code, out = self.check(shifted, front="")
        self.assertEqual(code, 1, out)
        self.assertIn("'Full table (A1)' opens slide 8, but A1 is page 9", out)
        self.assertIn("the contents page is 8", out)

    def test_link_to_no_slide_label_twice_and_not_listed(self):
        toc = '<div class="toc">\n<div>\n\n#### G\n\n- [**A1** One](#2)\n\n</div>\n</div>\n\n---\n\n'
        self.flagged("## One\n\n[x](#9)\n", "slide 9, which does not exist")
        self.flagged(toc + "## A1. One\n\ntext\n\n---\n\n## A1. Two\n\ntext\n", "A1 is the title of pages 2 and 3")
        self.flagged(toc + "## A1. One\n\ntext\n\n---\n\n## A2. Two\n\ntext\n", "A2 (page 3) is not on the contents page")
        self.clean(toc + "## A1. One\n\ntext\n\n---\n\n## A1. One (continued)\n\ntext\n")

    def test_labels_mean_nothing_without_labelled_titles(self):
        self.clean("## One\n\n[print on A4](#2)\n\n---\n\n## Two\n\ntext\n")

    def test_no_temporary_files_left(self):
        self.check("## One\n\ntext\n")
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.startswith(".")], [])


class Build(Case):
    def test_three_files_and_notes(self):
        f = self.deck("## One\n\ntext\n\n<!--\n第一段讲稿。\n\nSecond paragraph: it's \"quoted\" & <b>marked</b>, 5 < 6.\n-->\n\n---\n\n## Two\n\ntext\n\n<!-- Note: a remark with a colon -->\n")
        code, out = self.run_py("build_deck.py", f)
        self.assertEqual(code, 0, out)
        self.assertTrue(f.with_suffix(".pdf").read_bytes().startswith(b"%PDF"))
        self.assertIn("第一段讲稿", f.with_suffix(".html").read_text(encoding="utf-8"))
        self.assertIn("2 of 2", out)

    def test_missing_figure_keeps_the_old_files(self):
        f = self.deck("## One\n\n![](assets/none.png)\n")
        f.with_suffix(".pdf").write_text("old")
        code, out = self.run_py("build_deck.py", f)
        self.assertEqual(code, 2, out)
        self.assertEqual(f.with_suffix(".pdf").read_text(), "old")
        self.assertFalse(f.with_suffix(".html").exists())

    def test_figures_are_embedded(self):
        (self.dir / "assets/图 (1).png").write_bytes(PNG)
        f = self.deck("## One\n\n![w:100](assets/dot.png) ![w:90](<assets/图 (1).png>)\n\n---\n\n![bg right:40%](assets/dot.png)\n\n## Two\n\ntext\n")
        code, out = self.run_py("build_deck.py", f)
        self.assertEqual(code, 0, out)
        page = f.with_suffix(".html").read_text(encoding="utf-8")
        self.assertEqual(page.count("data:image/png;base64"), 3)
        self.assertNotIn("dot.png", page)

    def test_not_built_inside_the_deck_folder(self):
        # iCloud removes a file that was moved out of a folder deleted right after (2026-12-26)
        source = (HERE / "build_deck.py").read_text(encoding="utf-8")
        self.assertNotIn("dir=deck.parent", source)
        self.assertNotIn("os.replace", source)

    def test_read_only_folder(self):
        f = self.deck("## One\n\ntext\n")
        os.chmod(self.dir, 0o555)
        try:
            for script, code in (("build_deck.py", 2), ("check_deck.py", 1)):
                got, out = self.run_py(script, f)
                self.assertEqual(got, code, out)
                self.assertNotIn("Traceback", out)
        finally:
            os.chmod(self.dir, 0o755)

    def test_inline_styles_survive(self):
        f = self.deck('## One\n\n<div style="color: rgb(1, 2, 3)">x</div>\n')
        self.run_py("build_deck.py", f)
        self.assertIn("rgb(1, 2, 3)", f.with_suffix(".html").read_text(encoding="utf-8"))


class Sync(Case):
    def test_states_and_apply(self):
        css = self.root / ".vscode/beamer.css"
        now, known = sync_theme.releases()
        self.assertEqual(sync_theme.state(css, now, known), "current")
        css.write_text(css.read_text() + "\n/* a comment only */\n")
        self.assertEqual(sync_theme.state(css, now, known), "current")
        css.write_text(css.read_text() + "\nh2 { color: purple; }\n")
        own = css.read_text()
        self.run_py("sync_theme.py", "--apply", self.root)
        self.assertEqual(css.read_text(), own, "a customized copy was replaced")
        self.assertEqual(sync_theme.state(css, now, known | {sync_theme.raw(own)}), "outdated")
        css.write_text(own + "\n/* my remark */\n")
        self.assertEqual(sync_theme.state(css, now, known | {sync_theme.raw(own)}), "customized", "a remark would be lost")

    def test_setup_keeps_existing_settings(self):
        for old in ("{}", "{\n}\n", '{\n  // c\n  "editor.wordWrap": "on"\n}\n', '{ "markdown.marp.html": "all" }', '// keep the {draft} here\n{ "editor.tabSize": 2 }'):
            d = Path(tempfile.mkdtemp(dir=self.root))
            (d / ".vscode").mkdir()
            (d / ".vscode/settings.json").write_text(old)
            sync_theme.setup(d)
            text = (d / ".vscode/settings.json").read_text()
            data = json.loads("\n".join(l for l in text.splitlines() if not l.strip().startswith("//")))
            self.assertEqual(data["markdown.marp.html"], "all", text)
            self.assertEqual(data["markdown.marp.themes"], [".vscode/beamer.css"], text)


class Editor(Case):
    def export(self, f, *args):
        out = self.root / "e.html"
        r = subprocess.run(["node", str(HERE / "editor_export.js"), str(f), str(out), *map(str, args)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-500:])
        return out.read_text(encoding="utf-8")

    def test_editor_export_keeps_theme_and_styles(self):
        f = self.deck('<!-- _class: large-table -->\n\n## One\n\n<div style="color: rgb(1, 2, 3)">x</div>\n')
        sync_theme.setup(self.dir)
        for way in (("--open", self.root), ("--open", self.dir), ("--open", "none")):
            page = self.export(f, *way)
            self.assertIn("rgb(1, 2, 3)", page, way)
            self.assertIn("large-table", page.split("<section")[0], f"theme not loaded: {way}")

    def test_the_bug_of_20261225_is_reproduced(self):
        f = self.deck('## One\n\n<div style="color: rgb(1, 2, 3)">x</div>\n')
        s = self.root / ".vscode/settings.json"
        s.write_text(s.read_text().replace('"all"', "true"))
        self.assertNotIn("rgb(1, 2, 3)", self.export(f, "--open", self.root))


if __name__ == "__main__":
    unittest.main(verbosity=1)
