// simnet's own tests, on this checkout's simnet, in the browser's Python: node suite.mjs replay|rest [CORE_WHEEL]
import fs from "node:fs";
import path from "node:path";
import { boot, copy, repo } from "./boot.mjs";

const [part, core] = process.argv.slice(2);
const { py, site } = await boot({ core: core && path.resolve(core) });
copy(py, path.join(repo, "src/simnet"), `${site}/simnet`);
for (const name of ["tests", "scenarios", "tools", "examples", "spike"]) copy(py, path.join(repo, name), `/repo/${name}`);
py.FS.mkdirTree("/repo/docs");
for (const name of ["README.md", ...fs.readdirSync(path.join(repo, "docs")).filter((f) => f.endsWith(".md")).map((f) => `docs/${f}`)]) {
  py.FS.writeFile(`/repo/${name}`, fs.readFileSync(path.join(repo, name)));
}
const which = part === "replay" ? ["tests/test_replay.py"] : ["tests", "--ignore=tests/test_replay.py"];
py.globals.set("args", py.toPy(["-q", "--tb=short", "-W", "ignore", "-p", "no:cacheprovider", "--rootdir", "/repo", ...which]));
process.exitCode = py.runPython("import os, pytest; os.chdir('/repo'); int(pytest.main(args))");
