---
name: marp-beamer
description: >
  Marp / Marpit syntax and beamer.css theme mechanics (header/footer,
  definition blocks, tables, mathjax, local fonts, CSS debugging, CLI flags).
  Pairs with the `presentation` skill for storytelling, visuals, and teaching.
---

# Marp Beamer Skill

## How to use this skill

Read only the reference file(s) relevant to the current task. Do not load all files.

| Task | Read |
|------|------|
| Writing slide content, using directives, images, math | `references/marpit-syntax.md` |
| Building or debugging the beamer CSS theme | `references/beamer-css.md` |
| Generating a new deck or slide from a template | `references/slide-templates.md` |
| Setting up VS Code + registering the theme | `references/marpit-syntax.md` (§ VS Code setup) |
| Copying the ready-to-use CSS file | `assets/beamer.css` |
| Recolouring a deck for an institution | `references/beamer-css.md` (§ Customising the colour scheme) |
| Rendering to PDF/PNG from the terminal | `references/marpit-syntax.md` (§ Rendering from the CLI) |
| Checking slides after an edit | `marp --no-stdin … --images png` into a scratch folder, then view the changed pages (see § Rendering from the CLI); `scripts/check_deck.py` for empty slides |
| Label boxes, cards, banner, clean table: a block for the slide's content | `references/slide-templates.md` (§ Layout blocks); copy from `assets/example_deck.md` |
| Appendix: contents page, A1, A2 labels, links, back button | `references/slide-templates.md` (§ Appendix navigation) |
| Speaker notes + presenter mode | `references/marpit-syntax.md` (§ Speaker notes) |

---

## Customisation hierarchy — internalize this first

Every visual tweak in a Marp beamer deck operates at one of three levels.
Always pick the narrowest scope that satisfies the need.

```
Level 1 — Deck-wide (all slides)
  → Override :root tokens in the frontmatter style: block
  → Affects every slide simultaneously
  → Examples: --font-size, --pad-x, --primary, --table-max-width

Level 2 — Per-slide (one slide only)
  → Apply a class with <!-- _class: classname --> on that slide
  → Eleven ship in the theme: small-text, large-text, large-table, clean-table, tight, vcenter,
    center-table, small-table, wide-table, wide-defblock, wide-quote
  → Multiple classes are space-separated
  → Define section.classname { ... } in frontmatter style: ONLY for what
    those eleven do not cover, or to change one of their values

Level 3 — Inline (specific element, word, or line)
  → Use <span style="..."> for words/phrases
  → Use <div class="center">, <div class="caption"> for block-level
  → Requires "markdown.marp.html": "all" in .vscode/settings.json
```

**Critical constraint:** `:root` variable overrides do NOT work inside `_class`
rules — Marp does not re-evaluate CSS custom properties at section scope.
Target elements directly instead:

```yaml
# WRONG — has no effect:
section.my-slide { --font-size: 18px; }

# CORRECT — targets element directly:
section.my-slide { font-size: 18px; }
section.my-slide table { font-size: 0.7em; }
```

---

## Fonts: local only, chosen by the deck's `lang:`

| Deck frontmatter | Body font (Mac → Windows → fallback) |
|------------------|---------------------------------------|
| `lang: en-US` | Times New Roman (English text and its “quotes”) → Georgia → serif; Chinese characters inside fall to Songti SC / SimSun |
| `lang: zh-CN` | 宋体 for everything, including “” ‘’ …… : Songti SC → STSong → SimSun → Noto/Source Han Serif → PingFang SC / Microsoft YaHei → serif |
| `lang: zh-TW` / `zh-HK` | Songti TC → PMingLiU → … → PingFang TC / Microsoft JhengHei |
| code | Menlo → Consolas → Courier New |

- **Always set `lang:` explicitly.** Without it, Marp uses the build machine's OS locale, so the
  same deck can come out in Times on one machine and 宋体 on another.
- **Never add a web font or CDN `@import`.** On mainland and campus networks the request hangs rather
  than fails, and an exported HTML deck stays blank until it times out. PDF builds hide this.
  When a project copied an older `beamer.css`, check its first lines for `@import url(` and remove it.
- **Migrating an older deck:** add `lang:`, change `math: katex` to `mathjax`, and delete the
  `section { font-family: "Cambria", … }` line the old template put in the frontmatter. It
  outranks the English stack, and Cambria exists on Windows but not on a Mac without Office, so
  the deck renders in different fonts on different machines.
- **Use `math: mathjax`, not `katex`.** KaTeX loads its fonts from `cdn.jsdelivr.net`: with remote
  hosts blocked, a test deck took 24.5 s to load against 0.5 s for MathJax, which inlines SVG.
- To change a deck's face, override `--font-en` or `--font-zh` in `:root`, not `section { font-family }`
  (the `:lang()` rules outrank a plain `section` rule).

## Critical CSS design rules

Four areas of the beamer CSS require non-obvious rules. Each rule is intentional:
changing or removing it breaks the visual output in a way that is not immediately
obvious from the CSS alone.

### 1 — Tables: background only on cells, never on the table element

Tables need three properties together so the table element occupies exactly the
width of its columns and carries no background of its own:

```css
table {
  border-collapse: collapse; /* cells share borders, no gaps */
  background: none;          /* background on th/td only — never on table */
  width: fit-content;        /* table is exactly as wide as its columns */
}
```

If `background` is placed on `table` instead of the cells, or if `width` is set to
`100%`, a phantom column with a dark border appears to the right of the last real
column.

### 2 — Definition blocks: `overflow: hidden` on the parent, `border-radius: 0` on children

The `blockquote:has(> h4)` definition block has rounded corners. The correct pattern
is to round only the parent container and let `overflow: hidden` clip the children
flush to those corners:

```css
blockquote:has(> h4) {
  border-radius: var(--radius);
  overflow: hidden;   /* clips children flush — clean corner at the shared edge */
}
blockquote:has(> h4) h4 { border-radius: 0; }
blockquote:has(> h4) p  { border-radius: 0; }
```

If `border-radius` is applied to the child elements instead, the inward-curving
corners at the shared h4/p edge expose the parent background as a visible seam.

### 3 — Paragraph margins: use an explicit `p` rule, not the `*` reset

The CSS includes `* { margin: 0; padding: 0 }`, but the universal selector `*` has
specificity 0-0-0. Marp's built-in stylesheet ships with `p { margin: 0.5em 0 }` at
specificity 0-0-1, so it always wins over `*`. Without an explicit `p` rule in the
theme, paragraphs carry a 0.5 em top/bottom margin and a bold-label paragraph above
a bullet list produces a ~0.75 em gap.

The correct pattern is an explicit `p` rule at element specificity:

```css
p { margin: 0.15em 0; }
```

This sits after the heading block in the CSS and overrides Marp's built-in at equal
specificity via cascade order. The result is ~0.4 em spacing between a label and the
list below it — tight enough to look grouped, loose enough to breathe.

---

### 4 — Inline code chips have their own tokens, and keep their border

```css
code {
  background: var(--code-bg);
  color: var(--code-fg);
  border: 1px solid var(--code-border);
}
```

A chip inside a table sits on the even-row fill (`--bg-stripe2`), not on the white
slide background. If the two are the same hue at a similar lightness, the chip
vanishes and the code token reads as body text. The chip therefore gets tokens of
its own rather than borrowing a stripe colour, and the border stays so the edge
survives even when the fills are close.

When recolouring a deck, set `--code-bg` clearly darker than `--bg-stripe2` and
verify on an *even* table row. Details and the palette recipe:
`references/beamer-css.md`.

The same failure had a second instance: table cell borders were hardcoded
`#d0d0e8`, so every recoloured deck patched them by hand in its frontmatter. They
are now `--table-border`. **Any colour a palette should control must be a token** —
a hardcoded hex in the theme becomes a per-deck workaround that each deck has to
rediscover.

---

## Every deck is delivered as three files

`.md`, `.pdf` and `.html`, same name, same folder. The HTML is for presenting: it alone carries the
speaker notes (`p` opens the presenter view). Its figures are embedded, so either file works alone on any
computer. An HTML exported from the editor by hand links to `assets/` instead: keep it in the deck's folder.

```bash
PY=python3; M=<this skill>/scripts     # needs pyyaml
$PY $M/build_deck.py deck.md     # after every round of edits, and before handing over
```

It refreshes outdated theme copies, stops when a figure is missing, builds both files, confirms that every
speaker note is in the HTML, and reports empty slides, cut-off content, links to the wrong slide, undefined classes and editor
settings that would break the author's own export. Exit 0: delivered. 1: delivered, read the findings.
2: nothing written, the old files are untouched. Then look at the changed pages as pictures
(`marp --no-stdin deck.md --html --allow-local-files --theme-set <css> --images png -o <scratch>/p.png`):
the script finds what is broken, not what is ugly.

## Quick-start checklist for a new deck

1. `$PY $M/sync_theme.py --setup <deck folder>`: gives the folder its `.vscode/` (theme and settings).
   The author then reloads the editor window once (`Cmd+Shift+P → Reload Window`)
2. Frontmatter: `marp: true`, `theme: beamer`, `lang: zh-CN` or `en-US`, `math: mathjax`, `paginate: true`, `footer: '**Author** **Title** **Venue**'`.
   **No `# comments` on directive lines**: Marp keeps them as part of the value, which silently
   drops `theme:` and corrupts `lang:`
3. Palette in the frontmatter `style:` block: 9 colour tokens, all together
   (`references/beamer-css.md` § Customising the colour scheme). The `section.*` utility classes are already in the theme
4. First slide: `<!-- _class: title -->`
5. Each section: `<!-- header: 'Section Name' -->` (persists forward); `<!-- _header: '' -->` blanks one slide
   (a closing "Thanks" slide inherits the last header otherwise)
6. Speaker notes: a comment at the end of the slide, with a blank line before it
7. Build with `build_deck.py`. When calling `marp` directly, always pass `--no-stdin` (otherwise an agent's shell
   hangs without an error), `--html` (otherwise inline styles are dropped) and `--theme-set`, after the deck's
   path (it takes every path that follows it; without it the CLI uses a generic theme and still exits 0)

## The deck must survive the editor's export

The author reads, edits and exports decks by hand in VS Code or Positron. The editor uses the `.vscode/` of
the folder that is **open**, usually the project root, not the one next to the deck, and loads themes only
from inside that folder. So a clean CLI build alone proves nothing about the author's export (2026-12-25: a
deck passed every CLI check, and its editor export lost a slide's layout and the width of its boxes).

- `markdown.marp.html` is the string `"all"`; `true` is invalid and strips inline styles.
- Lay out blocks with classes: `cols`, `labelbox`, `cardrow`, `banner`, `toc` from the theme, others in a `<style scoped>` on the slide. Keep `style="…"` for small touches
  (a color, a size) whose loss would not break the slide.
- **One theme is edited: `assets/beamer.css`.** Every project holds a copy, refreshed without anyone
  remembering it: by `build_deck.py` for the deck being built, and by the post-commit hook of `~/.agents`
  for all projects. Never edit a copy; a deck's own look goes in its frontmatter. Copies with rules of their
  own ("customized", older decks) are left alone.

| Script | Use |
|---|---|
| `build_deck.py` | The normal way to build (above) |
| `check_deck.py` | The checks alone; `--source-only` without a browser, `--fix-settings` corrects the html value |
| `editor_export.js deck.md out.pdf --open <folder>` | The author's export itself: runs the installed extension's own command with the real settings (`--open none`: a deck opened as a single file). Use when an export looks wrong |
| `sync_theme.py` | Lists all theme copies and their state; `--setup <folder>` prepares a deck folder |
| `test_pipeline.py` | All of the above on small decks, 20 s. Run after changing the theme or a script, and after an update of marp or the extension |

---

## Where a change belongs

The recurring judgment call in this skill. Answer it before writing CSS anywhere.

| The change is… | Put it in |
|----------------|-----------|
| Structural, any `section.*` utility class, or a block that a second slide deck needs (general name, palette tokens) | `assets/beamer.css`, then sync every project copy |
| This deck's colours, body font (`--font-en` / `--font-zh`), or a token value this deck alone needs | The deck's frontmatter `style:` block |
| One word or phrase on one slide | Inline `<span style="…">` |

A `section.*` rule appearing in a deck's frontmatter means the rule belongs in the
theme. Two decks that both need it will otherwise drift apart, and a fix to one
never reaches the other. This happened with the first two decks built on this
skill: both carried the same eight copy-pasted utility rules until they were
promoted into `beamer.css`.
