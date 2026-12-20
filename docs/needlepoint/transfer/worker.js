// Runs the kit's Python tools in the browser (Pyodide) so the page stays responsive.
// Messages in:  {id, op: "boot"} | {id, op: "np", args} | {id, op: "put", path, bytes} | {id, op: "get", path}
//               {id, op: "json", path} | {id, op: "setjson", path, value} | {id, op: "ls", path} | {id, op: "py", code}
// Messages out: {id, ok, result} | {id, ok: false, error} | {log: "text"} | {progress: "text"}
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
importScripts(PYODIDE + "pyodide.js");

let py = null;
const say = (progress) => postMessage({ progress });

async function syncFS(populate) {
  await new Promise((res) => py.FS.syncfs(populate, () => res()));
}

async function boot() {
  say("Loading Python (first visit downloads about 30 MB, then it's cached)…");
  py = await loadPyodide({ indexURL: PYODIDE, stdout: (t) => postMessage({ log: t }), stderr: (t) => postMessage({ log: t }) });
  say("Loading the image tools…");
  await py.loadPackage(["numpy", "pillow", "scipy", "scikit-learn"]);
  say("Unpacking the needlepoint tools…");
  const files = await (await fetch("kit/manifest.json", { cache: "no-cache" })).json();
  let done = 0;
  const getFile = async (f) => {                    // a few tries each: a blip (or a site update mid-load) shouldn't stop everything
    const url = "kit/" + f.split("/").map(encodeURIComponent).join("/");
    for (let attempt = 1; ; attempt++) {
      try {
        const r = await fetch(attempt === 1 ? url : `${url}?retry=${attempt}-${Date.now()}`, { cache: "no-cache" });
        if (r.ok) return new Uint8Array(await r.arrayBuffer());
        if (attempt >= 4) throw new Error(`couldn't load kit/${f} (the site answered ${r.status})`);
      } catch (e) {
        if (attempt >= 4) throw new Error(`couldn't load kit/${f}: ${e.message}. Check the internet connection and reload the page.`);
      }
      await new Promise((res) => setTimeout(res, 600 * attempt));
    }
  };
  const queue = files.slice();
  await Promise.all(Array.from({ length: 8 }, async () => {   // 8 at a time
    while (queue.length) {
      const f = queue.shift();
      const b = await getFile(f);
      py.FS.mkdirTree("/kit/" + f.split("/").slice(0, -1).join("/"));
      py.FS.writeFile("/kit/" + f, b);
      if (++done % 10 === 0) say(`Unpacking the needlepoint tools… ${done}/${files.length}`);
    }
  }));
  for (const pkg of ["/kit/tools", "/kit/tools/threads"]) {      // package markers (empty; not served by GitHub Pages)
    py.FS.mkdirTree(pkg); try { py.FS.stat(pkg + "/__init__.py"); } catch { py.FS.writeFile(pkg + "/__init__.py", ""); }
  }
  py.FS.mkdirTree("/media");
  try { py.FS.mount(py.FS.filesystems.IDBFS, {}, "/media"); await syncFS(true); } catch (e) { postMessage({ log: "Designs won't be saved between visits here: " + e }); }
  await py.runPythonAsync(`
import os, sys, runpy, io, json
os.environ["NP_MEDIA"] = "/media"; os.environ["NP_NO_OPEN"] = "1"
sys.path.insert(0, "/kit")
for d in ("designs", "ideas", "gang", "threads", "archive/designs"):
    os.makedirs("/media/" + d, exist_ok=True)
if not os.path.exists("/media/threads/thread_colors_photo.json"):
    open("/media/threads/thread_colors_photo.json", "w").write("[]")
from tools import np as npc

def _run_module(module, args, quiet=False):
    old = sys.argv
    sys.argv = [module] + [str(a) for a in args]
    try:
        runpy.run_module("tools." + module, run_name="__main__", alter_sys=True)
        return 0
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code)
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally:
        sys.argv = old
npc.run_module = _run_module

def np_run(args):
    try:
        return npc.main(list(args)) or 0
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)

def stamp_dpi(path, dpi):
    """A scan with no DPI recorded gets the DPI the person scanned at (the page asks for 600)."""
    from PIL import Image
    im = Image.open(path)
    if im.info.get("dpi"):
        return round(im.info["dpi"][0])
    im.load()
    im.save(path, dpi=(dpi, dpi))
    return 0
`);
  await syncFS(false);
  say("Ready.");
  return true;
}

async function handle(m) {
  switch (m.op) {
    case "boot": return boot();
    case "np": {
      postMessage({ log: "\n$ np " + m.args.join(" ") });
      py.globals.set("_args", py.toPy(m.args));
      const rc = await py.runPythonAsync("np_run(_args)");
      await syncFS(false);
      return rc;
    }
    case "put": {
      const dir = m.path.split("/").slice(0, -1).join("/");
      py.FS.mkdirTree(dir);
      py.FS.writeFile(m.path, new Uint8Array(m.bytes));
      await syncFS(false);
      return true;
    }
    case "get": {
      try { return py.FS.readFile(m.path); } catch { return null; }
    }
    case "json": {
      try { return JSON.parse(py.FS.readFile(m.path, { encoding: "utf8" })); } catch { return null; }
    }
    case "setjson": {
      py.FS.writeFile(m.path, JSON.stringify(m.value, null, 2));
      await syncFS(false);
      return true;
    }
    case "ls": {
      try { return py.FS.readdir(m.path).filter((n) => n !== "." && n !== ".."); } catch { return []; }
    }
    case "py": {
      const r = await py.runPythonAsync(m.code);
      await syncFS(false);
      return r && r.toJs ? r.toJs() : r;
    }
    case "rm": {
      await py.runPythonAsync(`import shutil; shutil.rmtree(${JSON.stringify(m.path)}, ignore_errors=True)`);
      await syncFS(false);
      return true;
    }
  }
  throw new Error("unknown op " + m.op);
}

let queue = Promise.resolve();
onmessage = (e) => {
  const m = e.data;
  queue = queue.then(() => handle(m)).then(
    (result) => postMessage({ id: m.id, ok: true, result }),
    (err) => postMessage({ id: m.id, ok: false, error: String(err && err.message || err) })
  );
};
