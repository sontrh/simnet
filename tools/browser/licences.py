"""Collect the licences of everything the page ships itself: python3 licences.py CORE_SOURCE WHEELS_DIR... > licences.txt

The page serves two things built from other people's code: the core wheel (Rust crates) and bytecode.zip (Python
packages). Everything else is loaded from PyPI and jsDelivr by the browser. Run it where `cargo` can see the crates.
"""
import json, os, re, subprocess, sys, zipfile
from pathlib import Path

NAMES = re.compile(r"^(licen[cs]e|copying|notice|unlicense|copyright)", re.I)
root, wheels = Path(sys.argv[1]).resolve(), sys.argv[2:]
target = "wasm32-unknown-emscripten"
parts = []  # (what, licence, [texts])

meta = json.loads(subprocess.run(["cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform", target],
                                 cwd=root, check=True, capture_output=True, text=True).stdout)
tree = subprocess.run(["cargo", "tree", "--locked", "-e", "normal", "--target", target, "-p", "bittensor-core-py", "--features",
                       "pyo3/extension-module", "--prefix", "none", "--format", "{p}"], cwd=root, check=True, capture_output=True, text=True).stdout
used = {tuple(line.split()[:2]) for line in tree.splitlines() if line.strip()}
for p in sorted(meta["packages"], key=lambda p: (p["name"], p["version"])):
    if (p["name"], "v" + p["version"]) not in used:
        continue
    folder = Path(p["manifest_path"]).parent
    texts = [f.read_text(errors="replace") for f in sorted(folder.iterdir()) if f.is_file() and NAMES.match(f.name)]
    inside = folder.is_relative_to(root)
    parts.append((f"{p['name']} {p['version']}" + (" (from the bittensor-core source)" if inside else ""), p["license"] or "Apache-2.0, as bittensor-core", texts))
parts.append(("Rust standard library", "MIT OR Apache-2.0", []))

compiled = {n.split("/")[0] for n in zipfile.ZipFile(wheels[0]).namelist()}
for folder in wheels[1:]:
    for path in sorted(Path(folder).glob("*.whl")):
        z = zipfile.ZipFile(path)
        if not {n.split("/")[0] for n in z.namelist()} & compiled:
            continue
        info = next(n for n in z.namelist() if re.fullmatch(r"[^/]+\.dist-info/METADATA", n))
        head = z.read(info).decode(errors="replace").split("\n\n")[0]
        found = re.search(r"^License-Expression: (.+)$", head, re.M) or re.search(r"^Classifier: License :: (?:OSI Approved :: )?(.+)$", head, re.M) or re.search(r"^License: (.+)$", head, re.M)
        texts = [z.read(n).decode(errors="replace") for n in sorted(z.namelist()) if n.startswith(info.split("/")[0]) and NAMES.match(n.split("/")[-1])]
        name, version = re.search(r"^Name: (.+)$", head, re.M)[1], re.search(r"^Version: (.+)$", head, re.M)[1]
        parts.append((f"{name} {version} (Python)", found[1].strip() if found else "see its text", texts))

numbers, bodies = {}, []
print("What the page at https://sontrh.github.io/simnet/try/ ships that others wrote, and on what terms.")
print("The core wheel is bittensor-core 0.1.24, changed as tools/browser/core-browser.patch in the simnet repository shows.")
print("The fonts, Space Grotesk and JetBrains Mono, are under the SIL Open Font License: see fonts/.\n")
for what, licence, texts in parts:
    marks = []
    for text in texts:
        key = re.sub(r"\s+", " ", text).strip()
        if key not in numbers:
            numbers[key] = len(numbers) + 1
            bodies.append(text.strip("\n"))
        marks.append(f"[{numbers[key]}]")
    print(f"{what}: {licence} {' '.join(marks)}".rstrip())
for i, text in enumerate(bodies, 1):
    print(f"\n{'=' * 100}\n[{i}]\n\n{text}")
