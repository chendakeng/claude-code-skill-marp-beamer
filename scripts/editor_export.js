#!/usr/bin/env node
/* Export a deck exactly as the author's editor would, without opening the editor.

   Loads the installed Marp extension (Positron, VS Code or Cursor) in Node behind a small stand-in
   for the `vscode` API, reads the real user settings and the `.vscode/settings.json` of the folder
   given, and calls the extension's own "Export slide deck" command. What comes out is what the
   author gets from the menu, including a wrong setting or an old theme copy.

   Usage: node editor_export.js <deck.md> <output.html|pdf|png> [--open <folder>] [--untrusted]
     --open       the folder that is open in the editor (default: the nearest parent with .git,
                  else the nearest with .vscode); try each folder the author may open;
                  "none" is a deck opened as a single file
     --untrusted  behave as in a workspace that is not trusted
   Exit code 1 when the extension reports an error or writes no file. */
const fs = require("fs"), path = require("path"), os = require("os"), Module = require("module");

const argv = process.argv.slice(2), opt = { open: null, trusted: true }, pos = [];
for (let i = 0; i < argv.length; i++) {
  if (argv[i] === "--open") { const v = argv[++i]; if (v === "none") opt.none = true; else opt.open = path.resolve(v); }
  else if (argv[i] === "--untrusted") opt.trusted = false;
  else pos.push(path.resolve(argv[i]));
}
if (pos.length !== 2) { console.error("usage: editor_export.js deck.md out.html [--open folder]"); process.exit(2); }
const [deck, out] = pos;

function parents(p) { const r = []; for (let d = path.dirname(p); ; d = path.dirname(d)) { r.push(d); if (d === path.dirname(d)) return r; } }
const root = opt.none ? path.dirname(deck) : opt.open || parents(deck).find(d => fs.existsSync(d + "/.git")) || parents(deck).find(d => fs.existsSync(d + "/.vscode")) || path.dirname(deck);

const editors = [["Positron", ".positron"], ["Code", ".vscode"], ["Cursor", ".cursor"]];
let ext, userSettings;
for (const [app, dir] of editors) {
  const base = path.join(os.homedir(), dir, "extensions");
  const hit = fs.existsSync(base) && fs.readdirSync(base).filter(n => n.startsWith("marp-team.marp-vscode"))
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).pop();
  if (hit) { ext = path.join(base, hit); userSettings = path.join(os.homedir(), "Library/Application Support", app, "User/settings.json"); break; }
}
if (!ext) { console.error("no Marp extension found"); process.exit(2); }

// settings.json allows comments and trailing commas; strings are kept as they are
function jsonc(f) {
  if (!fs.existsSync(f)) return {};
  const s = fs.readFileSync(f, "utf8")
    .replace(/("(?:\\.|[^"\\])*")|\/\/[^\n]*|\/\*[\s\S]*?\*\//g, (m, q) => q || "")
    .replace(/("(?:\\.|[^"\\])*")|,(?=\s*[}\]])/g, (m, q) => q || "");
  return JSON.parse(s);
}
process.removeAllListeners("warning");
const pkg = JSON.parse(fs.readFileSync(path.join(ext, "package.json"), "utf8"));
const conf = {};
for (const c of [].concat(pkg.contributes.configuration)) for (const [k, v] of Object.entries(c.properties)) conf[k] = v.default;
const ws = opt.none ? {} : jsonc(path.join(root, ".vscode/settings.json"));
const restricted = pkg.capabilities.untrustedWorkspaces.restrictedConfigurations;
Object.assign(conf, jsonc(userSettings));
for (const [k, v] of Object.entries(ws)) if (opt.trusted || !restricted.includes(k)) conf[k] = v;
conf["markdown.marp.exportAutoOpen"] = false;

class Uri {
  constructor(scheme, p, authority = "") { Object.assign(this, { scheme, path: p, authority, query: "", fragment: "" }); }
  get fsPath() { return this.path; }
  static file(p) { return new Uri("file", p); }
  static parse(s) { const u = new URL(s); return new Uri(u.protocol.slice(0, -1), decodeURIComponent(u.pathname), u.host); }
  static joinPath(u, ...p) { return new Uri(u.scheme, path.posix.join(u.path, ...p), u.authority); }
  with(c) { return Object.assign(new Uri(this.scheme, this.path, this.authority), c); }
  toString() { return `${this.scheme}://${this.authority}${encodeURI(this.path)}`; }
}
// Anything the export does not depend on: callable, constructible, endless
const stub = new Proxy(function () {}, {
  get: (t, k) => k === "then" ? undefined : k === Symbol.toPrimitive ? () => "" : k === Symbol.iterator ? function* () {} : stub,
  apply: () => stub, construct: () => stub,
});
const over = (o) => new Proxy(o, { get: (t, k) => k in t ? t[k] : stub, set: (t, k, v) => { t[k] = v; return true; } });
const errors = [], commands = {};
const text = fs.readFileSync(deck, "utf8");
const folder = { uri: Uri.file(root), name: path.basename(root), index: 0 };
const document = { uri: Uri.file(deck), fileName: deck, languageId: "markdown", isUntitled: false, isDirty: false, version: 1, getText: () => text, lineCount: text.split("\n").length };
const say = async (m) => { errors.push(m); };
// The document is shown only after activation, so the extension's live diagnostics stay off
const editor = over({
  activeTextEditor: undefined, visibleTextEditors: [],
  showSaveDialog: async () => Uri.file(out), showErrorMessage: say, showWarningMessage: say, showInformationMessage: async () => {},
  withProgress: async (o, f) => f({ report() {} }, stub),
});
const vscode = over({
  Uri,
  workspace: over({
    isTrusted: opt.trusted, workspaceFolders: opt.none ? undefined : [folder], textDocuments: [],
    getWorkspaceFolder: (u) => !opt.none && (u.path === root || u.path.startsWith(root + "/")) ? folder : undefined,
    getConfiguration: (sec) => ({ get: (k, d) => { const v = conf[sec ? `${sec}.${k}` : k]; return v === undefined ? d : v; }, has: (k) => `${sec}.${k}` in conf, inspect: () => undefined }),
    fs: { readFile: async (u) => fs.promises.readFile(u.fsPath), writeFile: async (u, b) => fs.promises.writeFile(u.fsPath, b), delete: async (u) => fs.promises.unlink(u.fsPath), isWritableFileSystem: () => true },
  }),
  window: editor,
  commands: over({ registerCommand: (n, f) => { commands[n] = f; return { dispose() {} }; }, getCommands: async () => [], executeCommand: async () => {} }),
});
const load = Module._load;
Module._load = function (n, ...r) { return n === "vscode" ? vscode : load.call(this, n, ...r); };

(async () => {
  const mod = require(path.resolve(ext, pkg.main));
  await mod.activate({ subscriptions: [], extensionUri: Uri.file(ext), extensionPath: ext, globalState: stub, workspaceState: stub });
})().catch(e => console.error("activate: " + e.message)).then(async () => {
  if (!commands["markdown.marp.export"]) { console.error("the extension registered no export command (its interface changed?)"); process.exit(1); }
  const before = fs.existsSync(out) ? fs.statSync(out).mtimeMs : 0;
  editor.activeTextEditor = { document };
  await commands["markdown.marp.export"]();
  await new Promise(r => setTimeout(r, 300));
  const ok = fs.existsSync(out) && fs.statSync(out).size > 0 && fs.statSync(out).mtimeMs > before && !errors.length;
  for (const e of errors) console.error("extension: " + e);
  console.log(`${ok ? "OK" : "FAILED"}: ${path.basename(ext)}, folder open: ${opt.none ? "none" : root}, html: ${JSON.stringify(conf["markdown.marp.html"])}, themes: ${JSON.stringify(conf["markdown.marp.themes"])}`);
  process.exit(ok ? 0 : 1);
}).catch(e => { console.error(e); process.exit(1); });
