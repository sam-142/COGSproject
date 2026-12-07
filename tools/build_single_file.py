"""Build the card reconciliation page as one HTML file that runs entirely in the
browser: no pixi, no install, no server, no internet.

    python3 tools/build_single_file.py                          # no context built in
    python3 tools/build_single_file.py --context private/context # real context built in

Without --context it writes `dist/Card Reconciliation.html` (about 20 MB), which
is committed. Open it in Chrome, Edge, Safari or Firefox.

With --context it writes `private/Card Reconciliation.html` instead: that copy
contains those context files (the real vendor list), so it belongs with the
other real data in the gitignored private/ folder, and the build refuses to
write it into dist/.

How it works. The file holds:
  - Pyodide (Python compiled to WebAssembly) and PyYAML, the only package the
    Cogs need beyond the standard library. Downloaded once into .cache/ and
    checked against pinned SHA-256 hashes;
  - both Cogs' code and context folders, each Cog with its own copy of
    cog_transactions, exactly as in the repo;
  - the app's own server.py and page (app/static/index.html).

In the browser, the app's `App.run` and `_response` run unchanged. The only
substitution is `run_cog`: instead of `pixi run <task>` in a subprocess, it
calls the same Cog's command line (`auto_coder.cli.main(["code", ...])`,
`chase_list.cli.main(["draft", ...])`) with the same arguments, in Python's
in-memory file system. So the page can't drift from the command line any more
than the app can. Nothing is copied by hand: rebuild after any change.

Statements never touch the disk or the network: uploads and results live in
the browser tab's memory, and a Content-Security-Policy blocks every network
connection from the page. Closing the tab removes everything.

Standard library only.
"""
import argparse
import base64
import hashlib
import io
import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CACHE = REPO / ".cache" / "pyodide-0.26.4"
PYODIDE = {
    "core": ("https://github.com/pyodide/pyodide/releases/download/0.26.4/pyodide-core-0.26.4.tar.bz2",
             "70dba93432f3653155998cc9001f9c200182343c2f95165a2f9e9e4673fa35e8"),
    "yaml": ("https://cdn.jsdelivr.net/pyodide/v0.26.4/full/PyYAML-6.0.1-cp312-cp312-pyodide_2024_0_wasm32.whl",
             "7e2c1229550f6e6c64398b551fd70d641709a02df9ae08449c6625451ab68c2a"),
}
COGS = ["recurring-subscription-auto-coder-cog", "chase-list-builder-cog"]
# Built in with --context. Not the subscription list: it changes every month,
# so it's dropped into the page each time instead.
CONTEXT_NAMES = {"matching.yaml", "cards.yaml", "chase-policy.yaml", "message-template.md"}


def fetch(name):
    url, sha = PYODIDE[name]
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        print(f"downloading {url}")
        CACHE.mkdir(parents=True, exist_ok=True)
        data = urllib.request.urlopen(url, timeout=120).read()
        if hashlib.sha256(data).hexdigest() != sha:
            sys.exit(f"error: {path.name} doesn't match its pinned SHA-256; not using it")
        path.write_bytes(data)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        sys.exit(f"error: cached {path.name} doesn't match its pinned SHA-256; delete {CACHE} and rebuild")
    return data


def pyodide_files():
    tar = tarfile.open(fileobj=io.BytesIO(fetch("core")), mode="r:bz2")
    want = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
    return {n: tar.extractfile(f"pyodide/{n}").read() for n in want}


def repo_files(context_dir):
    """Path in the browser's file system -> bytes."""
    files = {}
    for cog in COGS:
        root = REPO / "cogs" / cog
        files[f"/repo/cogs/{cog}/pixi.toml"] = (root / "pixi.toml").read_bytes()
        for sub in ("src", "context"):
            for p in sorted((root / sub).rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".egg-info") \
                        and ".egg-info" not in str(p):
                    files[f"/repo/cogs/{cog}/{p.relative_to(root).as_posix()}"] = p.read_bytes()
    files["/repo/app/server.py"] = (REPO / "app" / "server.py").read_bytes()
    baked = []
    if context_dir:
        for p in sorted(Path(context_dir).iterdir()):
            if p.is_file() and p.name in CONTEXT_NAMES:
                files[f"/repo/context/{p.name}"] = p.read_bytes()
                baked.append(p.name)
    return files, baked


# Runs once in the browser, after Pyodide starts. The app's own code, with the
# one substitution described above.
BOOT = r'''
import contextlib, importlib, io, json, shutil, sys, traceback, zipfile
from pathlib import Path

zipfile.ZipFile("/tmp/pyyaml.whl").extractall(next(p for p in sys.path if p.endswith("site-packages")))
sys.path.insert(0, "/repo/app")
import server

ENTRY = {"code": "auto_coder.cli", "draft": "chase_list.cli"}
OWN = ("cog_transactions", "auto_coder", "chase_list")


def run_cog(manifest, task, args):
    """`pixi run <task> <args>`, in this Python: the Cog's own command line, with
    only that Cog's code importable (each Cog has its own cog_transactions)."""
    src = str(Path(manifest).parent / "src")
    for name in [m for m in sys.modules if m.split(".")[0] in OWN]:
        del sys.modules[name]
    sys.path[:] = [src] + [p for p in sys.path if not p.startswith("/repo/cogs/")]
    importlib.invalidate_caches()
    cli = importlib.import_module(ENTRY[task])
    out, err, code = io.StringIO(), io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            cli.main([task, *map(str, args)])
    except SystemExit as e:
        if isinstance(e.code, int):
            code = e.code
        elif e.code:
            err.write(f"error: {e.code}\n")
            code = 1
    if code:
        lines = [l for l in err.getvalue().splitlines() if l.startswith("error:")]
        raise server.CogError(lines[-1][len("error:"):].strip() if lines
                              else f"{Path(manifest).parent.name} failed (exit {code})")
    return out.getvalue()


server.run_cog = run_cog
CONTEXT = Path("/repo/context")
APP = server.App(CONTEXT if CONTEXT.is_dir() else None, None, "/work")


def clear():
    for run_id in list(APP.runs):
        shutil.rmtree(APP.workdir / run_id, ignore_errors=True)
        del APP.runs[run_id]
    shutil.rmtree("/in", ignore_errors=True)


def run(request):
    """request: JSON {statement: [name, path], context: [[name, path]]}."""
    req = json.loads(request)
    read = lambda pair: (pair[0], Path(pair[1]).read_bytes())
    statement, context = read(req["statement"]), [read(p) for p in req["context"]]
    clear()                                  # one run at a time: only the latest is kept
    try:
        resp = APP.run(statement, context)
        files = {name: str(path) for name, path in APP.runs[resp["run"]].items()}
        return json.dumps({"ok": True, "data": resp, "files": files})
    except (server.CogError, ValueError) as e:
        return json.dumps({"ok": False, "error": str(e)})
    except Exception:
        return json.dumps({"ok": False, "error": "Something went wrong: "
                           + traceback.format_exc().strip().splitlines()[-1]})
    finally:
        shutil.rmtree("/in", ignore_errors=True)
'''

LOADER = r'''
(() => {
  const statusEl = document.getElementById("status");
  const b64 = id => {
    const s = document.getElementById(id).textContent.trim();
    const bin = atob(s), out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  };
  // Pyodide asks for its parts with fetch(). Serve them from this file; refuse
  // everything else. (The Content-Security-Policy blocks the network anyway.)
  const EMBEDDED = {
    "pyodide.asm.wasm": ["b-wasm", "application/wasm"],
    "python_stdlib.zip": ["b-stdlib", "application/zip"],
    "pyodide-lock.json": ["b-lock", "application/json"],
  };
  window.fetch = async (url) => {
    const name = String(url && url.url ? url.url : url).split("?")[0].split("/").pop();
    const hit = EMBEDDED[name];
    if (!hit) throw new TypeError("This page doesn't use the network.");
    return new Response(b64(hit[0]), { headers: { "Content-Type": hit[1] } });
  };

  statusEl.textContent = "Starting up… (a few seconds)";
  const ready = (async () => {
    const py = await loadPyodide({ indexURL: "https://embedded.invalid/pyodide/",
                                   stdout: () => {}, stderr: () => {} });
    const files = JSON.parse(document.getElementById("files").textContent);
    for (const [path, data] of Object.entries(files)) {
      py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
      const bin = atob(data), out = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
      py.FS.writeFile(path, out);
    }
    document.getElementById("files").textContent = "";
    py.FS.writeFile("/tmp/pyyaml.whl", b64("b-yaml"));
    py.runPython(document.getElementById("boot").textContent);
    return py;
  })();
  ready.then(() => { if (statusEl.textContent.startsWith("Starting")) statusEl.textContent = "Ready."; },
             err => { statusEl.textContent = ""; const e = document.getElementById("error");
                      e.textContent = "This page couldn't start: " + err; e.hidden = false; });

  let current = {};          // file name -> path in Python's memory, for the latest run
  let urls = [];

  window.runInBrowser = async (files) => {
    const py = await ready;
    urls.forEach(u => URL.revokeObjectURL(u)); urls = [];
    let n = 0;
    const put = async (f, name) => {
      const path = `/in/${n++}`;
      py.FS.mkdirTree("/in");
      py.FS.writeFile(path, new Uint8Array(await f.arrayBuffer()));
      return [name || f.name, path];
    };
    // The subscription list keeps Google's download name; the Cogs know it as
    // subscription-list.xlsx (the same as the app's server does).
    const sublist = (files.sublist || []).slice(-1).map(f => put(f, "subscription-list.xlsx"));
    const req = { statement: await put(files.statement[0]),
                  context: await Promise.all(sublist) };
    const result = JSON.parse(py.globals.get("run")(JSON.stringify(req)));
    current = result.ok ? result.files : {};
    return result;
  };

  window.downloadURL = (run, name) => {
    const path = current[name];
    if (!path) return "#";
    const type = name.endsWith(".csv") ? "text/csv" : name.endsWith(".json") ? "application/json" : "text/markdown";
    const url = URL.createObjectURL(new Blob([py_read(path)], { type }));
    urls.push(url);
    return url;
  };
  let py_ref = null;
  ready.then(py => { py_ref = py; });
  const py_read = (path) => py_ref.FS.readFile(path);

  document.getElementById("clear").addEventListener("click", async () => {
    const py = await ready; py.globals.get("clear")(); current = {};
    urls.forEach(u => URL.revokeObjectURL(u)); urls = [];
  });
})();
'''

CSP = ("default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval'; "
       "style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'")


def page(baked):
    html = (REPO / "app" / "static" / "index.html").read_text(encoding="utf-8")

    def swap(old, new):
        nonlocal html
        if old not in html:
            sys.exit(f"error: app/static/index.html has changed; can't find: {old[:70]!r}")
        html = html.replace(old, new)

    swap('<meta charset="utf-8">',
         f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{CSP}">')
    swap("{{CONTEXT}}", ("built into this file: " + ", ".join(baked)) if baked
         else "none built into this file")
    swap("{{LOG}}", "not used in this version: every charge without a memo is drafted")
    swap('const TOKEN = "{{TOKEN}}";', 'const TOKEN = "";')
    swap('''      const res = await fetch("/run", { method: "POST", body, headers: { "X-Token": TOKEN } });
      const data = await res.json();
      if (!res.ok) { showError(data.error || "Something went wrong."); statusEl.textContent = ""; return; }
      show(data); statusEl.textContent = "Done.";
    } catch (err) {
      showError("Couldn't reach the app. Is it still running?"); statusEl.textContent = "";''',
         '''      const result = await window.runInBrowser(files);
      if (!result.ok) { showError(result.error); statusEl.textContent = ""; return; }
      show(result.data); statusEl.textContent = "Done.";
    } catch (err) {
      showError("Something went wrong: " + String(err && err.message || err).trim().split("\\n").pop());
      statusEl.textContent = "";''')
    swap("link.href = `/download/${encodeURIComponent(run)}/${encodeURIComponent(d.name)}?token=${encodeURIComponent(TOKEN)}`;",
         "link.href = window.downloadURL(run, d.name);")
    return html


def script(text):
    if re.search(r"</script", text, re.I):
        text = re.sub(r"</(script)", r"<\\/\1", text, flags=re.I)
    return f"<script>\n{text}\n</script>\n"


def blob(id_, data):
    return f'<script type="application/octet-stream" id="{id_}">{base64.b64encode(data).decode()}</script>\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--context", help="a context folder to build in (e.g. private/context)")
    ap.add_argument("--out", help="where to write it (default: dist/ without --context, private/ with it)")
    args = ap.parse_args()
    if args.context and not Path(args.context).is_dir():
        sys.exit(f"error: --context folder not found: {args.context}")
    dist = REPO / "dist"
    if args.out is None:
        args.out = str((REPO / "private" if args.context else dist) / "Card Reconciliation.html")
    # dist/ is committed; a copy with real context in it must never land there.
    if args.context and Path(args.out).resolve().is_relative_to(dist.resolve()):
        sys.exit("error: a copy with context built in contains real data and can't go in dist/, which "
                 "is committed. Leave out --out (it goes in private/), or pick a folder outside the repo")

    py = pyodide_files()
    yaml_whl = fetch("yaml")
    files, baked = repo_files(args.context)
    html = page(baked)

    payload = "".join([
        blob("b-wasm", py["pyodide.asm.wasm"]),
        blob("b-stdlib", py["python_stdlib.zip"]),
        blob("b-lock", py["pyodide-lock.json"]),
        blob("b-yaml", yaml_whl),
        '<script type="application/json" id="files">'
        + json.dumps({k: base64.b64encode(v).decode() for k, v in files.items()}) + "</script>\n",
        f'<script type="text/x-python" id="boot">{BOOT}</script>\n',
        script(py["pyodide.asm.js"].decode("utf-8")),
        script(py["pyodide.js"].decode("utf-8")),
        script(LOADER),
    ])
    if "</body>" not in html:
        sys.exit("error: app/static/index.html has no </body>")
    html = html.replace("</body>", payload + "</body>")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB)"
          + (f", with context built in: {', '.join(baked)}" if baked else ", no context built in"))


if __name__ == "__main__":
    main()
