// What the page's buttons run, with the wheels the page loads: node page.mjs [CORE_WHEEL]
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { boot, copy, page, repo } from "./boot.mjs";

const { py } = await boot({ core: process.argv[2] && path.resolve(process.argv[2]) });
const demo = py.pyimport("demo");
const example = (name) => fs.readFileSync(path.join(page, `examples/${name}.py`), "utf8");
const pageScript = fs.readFileSync(path.join(page, "page.js"), "utf8");

const bug = JSON.parse(demo.test(example("validator")));
assert.equal(bug.passed, false);
assert.equal(bug.line, 9);
assert.match(bug.message, /rate limit is 50 blocks/);
assert.equal(JSON.parse(demo.test(example("fixed"))).passed, true);

const weights = await (await fetch(pageScript.match(/const RADIANT = "([^"]+)"/)[1])).text();
const radiant = JSON.parse(demo.test(example("radiant"), JSON.stringify({ "chain/__init__.py": "", "chain/weights.py": weights })));
assert.equal(radiant.passed, true, radiant.output);

assert.equal(JSON.parse(demo.test("def test_x(:\n  pass")).message, "SyntaxError: invalid syntax");
const paid = (stake) => JSON.parse(demo.collude(stake)).bars.at(-1).paid;
assert.ok(paid(35) < 0.05);
assert.ok(paid(50) > 0.99);

copy(py, path.join(repo, "tests/fixtures/epochs"), "/tmp/epochs");
const files = JSON.parse(fs.readFileSync(path.join(page, "epochs.json"))).map((row) => row[3]);
assert.deepEqual([...files].sort(), fs.readdirSync(path.join(repo, "tests/fixtures/epochs")).sort());
assert.ok(JSON.parse(demo.replay(`/tmp/epochs/${files[0]}`)).steps <= 2);
console.log("the page's examples behave as the page says");
