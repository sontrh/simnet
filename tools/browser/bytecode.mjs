// Compile every module the page imports, so that a visitor's browser does not have to: writes docs/try/bytecode.zip.
// They are "checked hash" .pyc files: Python uses one only if it matches the source in the wheel.
import fs from "node:fs";
import path from "node:path";
import { boot, page } from "./boot.mjs";

const { py } = await boot({ bytecode: false });
py.pyimport("demo").test(fs.readFileSync(path.join(page, "examples/validator.py"), "utf8"));
py.runPython(`
import importlib._bootstrap_external as loader, importlib.util, os, site, sys, zipfile
root = site.getsitepackages()[0]
with zipfile.ZipFile("/tmp/bytecode.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    files = {m.__file__ for m in list(sys.modules.values()) if (getattr(m, "__file__", None) or "").endswith(".py")}
    for file in sorted(f for f in files if f.startswith(root) and os.path.basename(f) not in ("browser.py", "demo.py")):
        source = open(file, "rb").read()
        code = compile(source, file, "exec", dont_inherit=True)
        name = os.path.relpath(importlib.util.cache_from_source(file), root)
        z.writestr(zipfile.ZipInfo(name), loader._code_to_hash_pyc(code, importlib.util.source_hash(source), True), zipfile.ZIP_DEFLATED, 9)
    print(len(z.namelist()), "modules")
`);
fs.writeFileSync(path.join(page, "bytecode.zip"), py.FS.readFile("/tmp/bytecode.zip"));
