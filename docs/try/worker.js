// Runs CPython (Pyodide), the bittensor SDK and simnet off the page's own thread.
const here = new URL("./", import.meta.url);
let python;

const say = (stage, detail = "") => postMessage({ stage, detail });

async function bytes(url, integrity = "") {
  const answer = await fetch(url, { integrity }).catch(() => { throw new Error(`could not load ${new URL(url).pathname.split("/").pop()} from ${new URL(url).host}`); });
  if (!answer.ok) throw new Error(`${url}: HTTP ${answer.status}`);
  return answer.arrayBuffer();
}

async function boot() {
  const list = await (await fetch(new URL("packages.json", here))).json();
  const cdn = `https://cdn.jsdelivr.net/pyodide/v${list.pyodide}/full/`;
  say("python");
  const { loadPyodide } = await import(cdn + "pyodide.mjs");
  const quiet = { messageCallback() {}, errorCallback: console.error };
  const [py, wheels, bytecode] = await Promise.all([
    loadPyodide({ indexURL: cdn, packages: list.packages }),
    Promise.all(Object.entries(list.wheels).map(([url, hash]) => bytes(url, hash))), // as pinned, or not at all
    bytes(new URL("bytecode.zip", here)), // the same modules, compiled; Python checks each against its source
  ]);
  say("sdk");
  const site = py.runPython("import site; site.getsitepackages()[0]");
  for (const wheel of wheels) py.unpackArchive(wheel, "wheel", { extractDir: site });
  await py.loadPackage(new URL(list.core, here).href, quiet);
  py.unpackArchive(bytecode, "zip", { extractDir: site });
  for (const name of ["browser.py", "demo.py"]) {
    py.FS.writeFile(`${site}/${name}`, await (await fetch(new URL(name, here))).text());
  }
  say("import");
  py.runPython("import browser; browser.install(); import demo, pytest");
  return py;
}

let epochs;
async function captures(py) {
  epochs ??= bytes(new URL("epochs.zip", here)).then((zip) => py.unpackArchive(zip, "zip", { extractDir: "/tmp/epochs" }));
  await epochs;
}

const calls = {
  about: (py) => py.globals.get("about")(),
  test: (py, code, files) => py.globals.get("test")(code, files),
  collude: (py, percent, id) => {
    let last = 0;
    return py.globals.get("collude")(percent, (done, all) => {
      const now = performance.now();
      if (now - last > 60) postMessage({ id, done, all }), (last = now);
    });
  },
  replay: async (py, file) => {
    await captures(py);
    return py.globals.get("replay")("/tmp/epochs/" + file);
  },
};

onmessage = async ({ data: { id, call, args } }) => {
  try {
    python ??= boot().then((py) => (py.runPython("from demo import about, test, collude, replay"), py))
      .catch((error) => { python = undefined; throw error; }); // so that the next press tries again
    const py = await python;
    say("ready");
    const extra = call === "collude" ? [id] : [];
    postMessage({ id, result: JSON.parse(await calls[call](py, ...args, ...extra)) });
  } catch (error) {
    postMessage({ id, error: String(error.message ?? error) });
  }
};
