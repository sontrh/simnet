// Start what docs/try/worker.js starts, in Node: the same Pyodide, wheels and stand-ins.
import { loadPyodide } from "pyodide";
import fs from "node:fs";
import path from "node:path";

export const repo = path.resolve(import.meta.dirname, "../..");
export const page = path.join(repo, "docs/try");
const cache = path.join(import.meta.dirname, "cache");
const plain = (b) => b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);

export async function boot({ bytecode = true, core } = {}) {
  const list = JSON.parse(fs.readFileSync(path.join(page, "packages.json")));
  fs.mkdirSync(cache, { recursive: true });
  const quiet = { messageCallback() {}, errorCallback: console.error };
  const py = await loadPyodide({ packageCacheDir: cache });
  await py.loadPackage(list.packages, quiet);
  const site = py.runPython("import site; site.getsitepackages()[0]");
  for (const [url, integrity] of Object.entries(list.wheels)) {
    const file = path.join(cache, url.split("/").pop());
    if (!fs.existsSync(file)) fs.writeFileSync(file, new Uint8Array(await (await fetch(url, { integrity })).arrayBuffer()));
    py.unpackArchive(plain(fs.readFileSync(file)), "wheel", { extractDir: site });
  }
  await py.loadPackage(core ?? path.join(page, list.core), quiet);
  if (bytecode) py.unpackArchive(plain(fs.readFileSync(path.join(page, "bytecode.zip"))), "zip", { extractDir: site });
  for (const name of ["browser.py", "demo.py"]) py.FS.writeFile(`${site}/${name}`, fs.readFileSync(path.join(page, name), "utf8"));
  py.runPython("import browser; browser.install()");
  return { py, site };
}

/** Copy a folder of this repository into Python's file system. */
export function copy(py, from, to) {
  py.FS.mkdirTree(to);
  for (const f of fs.readdirSync(from, { withFileTypes: true })) {
    if (["__pycache__", "node_modules", "cache"].includes(f.name)) continue;
    const [a, b] = [path.join(from, f.name), `${to}/${f.name}`];
    f.isDirectory() ? copy(py, a, b) : py.FS.writeFile(b, new Uint8Array(fs.readFileSync(a)));
  }
}
