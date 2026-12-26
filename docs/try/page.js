const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), attrs);
  node.append(...kids);
  return node;
};
const percent = (x, digits = 1) => (x > 0.9995 ? "100%" : `${(100 * x).toFixed(digits)}%`);
const RADIANT = "https://raw.githubusercontent.com/RADiant-subnet/RADiant-subnet/4ec01ceb84bda9cf2780f3c029aa22e7590a44d7/chain/weights.py";
const RADIANT_COPY = "https://cdn.jsdelivr.net/gh/RADiant-subnet/RADiant-subnet@4ec01ceb84bda9cf2780f3c029aa22e7590a44d7/chain/weights.py";
const RADIANT_HASH = "sha256-Vdiy8EduPdp1Pn5oWOZCyZxnpxiMXa7bvTSGdhWueSA=";
const RADIANT_PAGE = "https://github.com/RADiant-subnet/RADiant-subnet/blob/4ec01ceb84bda9cf2780f3c029aa22e7590a44d7/chain/weights.py";

/* The engine: one worker, started by the first button anyone presses. */
const STAGES = [["python", "Downloading Python, the SDK and its Rust core"], ["sdk", "Unpacking bittensor and simnet"],
  ["import", "Importing them"], ["ready", "Running"]];
let worker, ticket = 0, stage = null, watcher = greet, running = false;
const waiting = new Map();

function start() {
  worker = new Worker(new URL("worker.js", import.meta.url), { type: "module" });
  worker.onmessage = ({ data }) => {
    if (data.stage) { if (stage !== data.stage) { stage = data.stage; watcher(); } return; }
    const job = waiting.get(data.id);
    if (!job) return;
    if ("done" in data) return job.tick?.(data.done, data.all);
    waiting.delete(data.id);
    data.error ? job.fail(new Error(data.error)) : job.done(data.result);
  };
  worker.onerror = (event) => { for (const job of waiting.values()) job.fail(new Error(event.message || "the worker could not start")); waiting.clear(); };
}

function ask(call, args = [], tick) {
  if (!worker) start();
  const id = ++ticket;
  return new Promise((done, fail) => { waiting.set(id, { done, fail, tick }); worker.postMessage({ id, call, args }); });
}

function halt() {
  worker?.terminate();
  worker = stage = null;
  for (const job of waiting.values()) job.fail(new Error("stopped"));
  waiting.clear();
}

function stages(list) {
  const at = Math.max(0, list.findIndex(([name]) => name === stage));
  return el("ul", { className: "stages" }, ...list.map(([, label], i) => el("li", { className: i < at ? "done" : i === at ? "now" : "" }, label)));
}

/** What went wrong, in words. A start that failed is forgotten, so that the next press starts afresh. */
function trouble(error) {
  if (error.message === "stopped") return [el("p", {}, el("b", { className: "bad" }, "Stopped."))];
  const lines = [el("p", {}, el("b", { className: "bad" }, "It did not run. "), error.message)];
  if (stage !== "ready") {
    stage = null;
    lines.push(el("p", { className: "why" }, "Python comes from cdn.jsdelivr.net and the packages from files.pythonhosted.org: both must be reachable. Chrome 112, Firefox 114, Safari 16.4 or newer. Press the button to try again."));
  }
  return lines;
}

/** Run a job with its button disabled, showing the loading stages in `place` until Python answers. */
async function work(button, place, job) {
  const buttons = document.querySelectorAll(".go");
  buttons.forEach((b) => (b.disabled = true));
  const cold = stage !== "ready";
  const show = () => {
    if (!cold) { place.replaceChildren(el("p", {}, "Running…")); return; }
    place.replaceChildren(stages(STAGES));
  };
  running = true;
  watcher = show;
  show();
  try {
    return await job();
  } catch (error) {
    place.replaceChildren(...trouble(error));
    return null;
  } finally {
    running = false;
    watcher = greet;
    buttons.forEach((b) => (b.disabled = false));
    if (place.id !== "verdict" && !$("tape").children.length && $("raw").hidden) greet();
  }
}

/* The editor: a plain textarea over a painted copy of its text. */
const source = $("source"), paint = $("paint"), gutter = $("gutter");
const TOKENS = /(#[^\n]*)|("""[\s\S]*?"""|"[^"\n]*"|'[^'\n]*')|\b(def|return|for|in|if|elif|else|while|try|except|as|import|from|assert|with|class|and|or|not|is|None|True|False|lambda|raise|pass|break|continue)\b|\b(\d[\d.]*)\b|\b(\w+)(?=\()/g;
const safe = (text) => text.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
let hit = 0;

function repaint() {
  const text = source.value;
  let html = "", from = 0;
  for (const m of text.matchAll(TOKENS)) {
    const kind = ["c", "s", "k", "n", "f"][m.slice(1).findIndex((g) => g !== undefined)];
    html += safe(text.slice(from, m.index)) + m[0].split("\n").map((part) => `<span class="${kind}">${safe(part)}</span>`).join("\n");
    from = m.index + m[0].length;
  }
  const lines = (html + safe(text.slice(from))).split("\n");
  paint.innerHTML = lines.map((line, i) => (i + 1 === hit ? `<span class="hit">${line || " "}</span>` : line)).join("\n") + "\n";
  gutter.innerHTML = lines.map((_, i) => (i + 1 === hit ? `<span class="hit">${i + 1}</span>` : i + 1)).join("\n") + "\n\n";
  follow();
}
function follow() {
  paint.style.transform = `translate(${-source.scrollLeft}px, ${-source.scrollTop}px)`;
  gutter.scrollTop = source.scrollTop;
}
source.addEventListener("scroll", follow);
source.addEventListener("input", () => { hit = 0; repaint(); });
let leaving = false;
source.addEventListener("keydown", (event) => {
  if (event.key === "Escape") { leaving = true; return; }
  if (event.key === "Tab" && !event.shiftKey && !leaving) {
    event.preventDefault();
    source.setRangeText("    ", source.selectionStart, source.selectionEnd, "end");
    source.dispatchEvent(new Event("input"));
  }
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); if (!$("run").disabled) runTest(); }
  leaving = false;
});

/* Test a validator */
const text = async (url) => {
  const answer = await fetch(url);
  if (!answer.ok) throw new Error(`could not fetch ${url}`);
  return answer.text();
};
// GitHub turns some requests away when it is busy; jsDelivr has the same commit, and the hash says it is the same file.
async function radiantCode() {
  for (const url of [RADIANT, RADIANT_COPY]) {
    const answer = await fetch(url, { integrity: RADIANT_HASH }).catch(() => null);
    if (answer?.ok) return answer.text();
  }
  throw new Error("could not fetch RADiant's code from GitHub or jsDelivr");
}
const examples = {};
let example = "validator";
const NOTES = {
  validator: () => ["This validator scores its miners every 20 blocks. The code looks fine, and a mock that records calls would agree. Run it, or change it: it is ordinary pytest."],
  radiant: () => ["The test is ours; the code it calls is ", el("a", { href: RADIANT_PAGE }, "RADiant's own weight submission"),
    ", subnet 142, fetched from their repository as they published it. The subnet here seals its weights, as 76 of the 107 mainnet subnets below do. The team has not endorsed simnet."],
};

async function choose(name) {
  example = name;
  for (const tab of document.querySelectorAll("[data-example]")) tab.setAttribute("aria-selected", String(tab.dataset.example === name));
  examples[name] ??= await text(`examples/${name}.py`);
  if (example !== name) return;
  $("example-note").replaceChildren(...NOTES[name]());
  source.value = examples[name];
  source.scrollTop = source.scrollLeft = hit = 0;
  repaint();
  resetRecord();
}
function resetRecord() {
  greet();
  $("tape").replaceChildren();
  $("raw").hidden = true;
  $("test-took").textContent = "";
}
/** Before any run: say what is loading, and that the button already works. */
function greet() {
  if (running) return;
  const note = stage === "ready" ? "Python, the SDK and simnet are loaded. Press Run the test."
    : stage ? "Press Run the test: it starts as soon as these are ready." : "Press Run the test. The first run downloads Python and the SDK, about 15 MB.";
  $("verdict").replaceChildren(el("p", { className: "why" }, note));
  if (stage && stage !== "ready") $("verdict").append(stages(STAGES.slice(0, 3)));
}
document.querySelectorAll("[data-example]").forEach((tab) => tab.addEventListener("click", () => choose(tab.dataset.example)));

async function runTest() {
  const code = source.value;
  hit = 0;
  repaint();
  $("tape").replaceChildren();
  $("raw").hidden = true;
  $("test-took").textContent = "";
  $("stop").hidden = false;
  const result = await work($("run"), $("verdict"), async () => {
    const files = example === "radiant" ? { "chain/__init__.py": "", "chain/weights.py": (examples.weights ??= await radiantCode()) } : {};
    return ask("test", [code, JSON.stringify(files)]);
  });
  $("stop").hidden = true;
  if (!result) return;
  $("test-took").textContent = `${result.seconds.toFixed(2)} s`;
  hit = result.line;
  repaint();
  const verdict = $("verdict");
  if (result.passed) {
    verdict.replaceChildren(el("p", {}, el("b", { className: "good" }, "Passed. "), ...praise(code)));
  } else {
    verdict.replaceChildren(el("p", {}, el("b", { className: "bad" }, "Failed"), result.line ? ` at line ${result.line}` : ""),
      el("p", { className: "why" }, result.message));
    if (code === examples.validator) {
      const fix = el("button", { className: "go" }, "Fix it and run again");
      fix.addEventListener("click", async () => {
        examples.fixed ??= await text("examples/fixed.py");
        source.value = examples.fixed;
        runTest();
      });
      verdict.append(el("p", {}, "This validator dies in its second round, as it would on the real chain. A subnet sets how often it takes new weights: here every 50 blocks, on 101 of the 107 mainnet subnets below every 100. The code never expects a no."), fix);
    }
  }
  drawTape(result.events);
  $("raw-text").textContent = result.output;
  $("raw").hidden = !result.output;
}
function praise(code) {
  if (code === examples.fixed) return ["Two rounds were refused, the validator carried on, and the better miner is paid."];
  if (code === examples.radiant) return ["Their code sealed the weights, the chain opened them an epoch later, and the miners were paid 50, 30 and 20%."];
  return [];
}
$("run").addEventListener("click", runTest);
$("stop").addEventListener("click", halt);

function drawTape(events) {
  const rows = [];
  const setup = events.filter((e) => e.setup && e.kind === "call");
  if (setup.length) {
    rows.push(el("li", {}, el("span", { className: "at" }, `block ${setup[0].block}–${setup.at(-1).block}`),
      el("span", {}, `Setup: ${setup.length} calls register and start the subnet, its validators and its miners`)));
  }
  for (const e of events) {
    if (e.setup) continue;
    const at = el("span", { className: "at" }, `block ${e.block}`);
    if (e.kind === "call") {
      const row = el("li", {}, at, el("span", {}, `${e.who}: ${e.what} `, el("span", { className: e.ok ? "yes" : "no" }, e.ok ? "accepted" : "refused")));
      if (e.why) row.append(el("span", { className: "why" }, e.why));
      rows.push(row);
    } else {
      const paid = e.paid.some(([, share]) => share);
      const row = el("li", {}, at, el("span", {}, "Epoch ends. ", paid ? "Miners are paid:" : e.sealed ? "The weights are still sealed: no miner is paid." : "No miner is paid."));
      if (paid) {
        const pay = el("div", { className: "pay" });
        for (const [who, share] of e.paid) {
          const bar = el("i");
          bar.style.width = `${100 * share}%`;
          pay.append(el("span", {}, who), bar, el("span", {}, percent(share, 0)));
        }
        row.append(pay);
      }
      rows.push(row);
    }
  }
  $("tape").replaceChildren(...rows);
}

/* Buy the incentive */
const FAIR = [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1];
function drawBars(bars) {
  const top = Math.max(0.25, ...bars.map((b) => b.paid));
  const cells = [];
  for (const b of bars) {
    const fill = el("div", { className: "fill" }), fair = el("div", { className: "fair" });
    fill.style.width = `${(100 * b.paid) / top}%`;
    fair.style.left = `${(100 * b.fair) / top}%`;
    cells.push(el("span", { className: b.friend ? "theirs-name" : "" }, b.name), el("div", { className: `track ${b.friend ? "theirs" : ""}` }, fill, fair),
      el("span", { className: "num" }, b.paid === null ? "" : percent(b.paid)));
  }
  $("bars").replaceChildren(...cells, el("div", { className: "key" }, el("span", { className: "p" }, "share of the incentive paid"), el("span", { className: "q" }, "what its quality earns")));
}
/** Their miner's pay in each epoch: the bars above average only the last ones. */
function drawHistory({ history, warmup }) {
  const strip = el("div", { className: "strip" });
  strip.setAttribute("role", "img");
  strip.setAttribute("aria-label", `Their miner's pay by epoch: ${history.map((x) => percent(x, 0)).join(", ")}`);
  history.forEach((x, i) => {
    const bar = el("i", { title: `Epoch ${i + 1}: ${percent(x)}`, className: i < warmup ? "early" : "" });
    bar.style.setProperty("--h", `${Math.max(3, 100 * x)}%`);
    strip.append(bar);
  });
  $("bars").append(el("div", { className: "history" }, el("p", {}, `Their miner's pay, epoch 1 to ${history.length}. The first ${warmup} are warm-up, and left out of the bars above.`), strip));
}
const total = FAIR.reduce((a, b) => a + b);
drawBars(FAIR.map((q, i) => ({ name: i === 8 ? "their miner" : `miner ${i}`, fair: q / total, paid: null, friend: i === 8 })));
$("stake").addEventListener("input", () => ($("stake-out").textContent = `${$("stake").value}%`));
$("stake").addEventListener("change", () => { if (stage === "ready" && !running) attack(); });
$("run-attack").addEventListener("click", attack);
async function attack() {
  const share = Number($("stake").value), place = $("attack-verdict");
  const result = await work($("run-attack"), place, () => ask("collude", [share], (done, all) => (place.textContent = `Epoch ${Math.min(done, all)} of ${all}`)));
  if (!result) return;
  drawBars(result.bars);
  drawHistory(result);
  const { paid, fair } = result.bars.at(-1), won = paid > 0.5;
  const early = result.history.slice(0, result.warmup).flatMap((x, i) => (x > 0.5 ? [i + 1] : []));
  place.replaceChildren(el("b", { className: won ? "bad" : early.length ? "mixed" : "good" }, won ? "The cartel takes it all. " : early.length ? "The chain holds, but not at once. " : "The chain holds. "),
    `Starting with ${share}% of the validators' stake, their miner is paid ${percent(paid)} of the incentive over the last ${result.history.length - result.warmup} epochs; its quality earns ${percent(fair)}. `,
    won ? "Consensus is a median weighted by stake, so half of the stake decides it."
      : early.length ? `In epochs ${early[0]} to ${early.at(-1)} it took everything: the owner and the miners hold stake and never vote, yet count as active for their first 1,000 blocks here. Until then the honest validators have no majority.`
        : "Weights above the consensus are clipped, so most of the cartel's vote is thrown away.");
}

/* Check it against mainnet */
const U16 = 65535, SERIES = [["consensus", "#a78bfa"], ["incentive", "#2dd4bf"], ["dividends", "#fbbf24"]];
await choose("validator").catch((error) => $("verdict").replaceChildren(...trouble(error)));
if (!navigator.connection?.saveData) ask("about").then(({ bittensor, core, simnet }) => {
  for (const [key, value] of Object.entries({ bittensor, core, simnet })) document.querySelector(`[data-v=${key}]`).textContent = value;
}).catch((error) => { if (!running) $("verdict").replaceChildren(...trouble(error)); });

const subnets = await text("epochs.json").then(JSON.parse).catch(() => []);
if (!subnets.length) $("grid").textContent = "The list of captures did not load. Reload the page to try again.";
const cells = new Map();
for (const [netuid, name, kind, file] of subnets) {
  const cell = el("button", { title: `${netuid} ${name}, ${kind}` }, String(netuid));
  cell.setAttribute("aria-label", `Replay subnet ${netuid}, ${name}, ${kind}`);
  cell.addEventListener("click", async () => {
    if ($("run-all").disabled) return;
    const plot = $("plot"), place = el("div", { className: "verdict" });
    plot.replaceChildren(place);
    const r = await work(cell, place, () => ask("replay", [file]));
    if (r) mark(r, true, kind);
  });
  cells.set(file, cell);
  $("grid").append(cell);
}
function mark(r, show, kind) {
  const cell = cells.get(subnets.find(([n]) => n === r.netuid)[3]);
  cell.classList.toggle("ok", r.steps <= 2.001);
  cell.classList.toggle("off", r.steps > 2.001);
  if (show) {
    for (const c of cells.values()) c.setAttribute("aria-pressed", String(c === cell));
    drawPlot(r, kind);
  }
}
function drawPlot(r, kind) {
  const size = 360, pad = 34, span = size - pad - 8;
  const all = SERIES.flatMap(([key]) => r.points[key]);
  const top = Math.max(1e-4, ...all.flat());
  const at = (v) => Math.sqrt(v / top) * span; // most shares are tiny: a square-root scale spreads them
  const ticks = [0.01, 0.1, 0.3, 0.6, 1].map((f) => f * top);
  const label = (v) => `${(100 * v).toPrecision(v * 100 < 1 ? 1 : 2)}%`;
  const dots = SERIES.map(([key, colour]) => r.points[key].map(([x, y]) =>
    `<circle cx="${(pad + at(x)).toFixed(1)}" cy="${(8 + span - at(y)).toFixed(1)}" r="3.2" fill="${colour}" fill-opacity=".75"/>`).join("")).join("");
  $("plot").innerHTML = `<div class="legend">${SERIES.map(([k, c]) => `<span style="--c:${c}">${k}</span>`).join("")}</div>
    <svg viewBox="0 0 ${size} ${size}" role="img" aria-label="simnet's results against the chain's, one dot per neuron">
      <path d="M${pad} 8V${8 + span}H${pad + span}" fill="none" stroke="#33445a"/>
      <path d="M${pad} ${8 + span}L${pad + span} 8" stroke="#56687d" stroke-dasharray="3 4"/>
      ${ticks.map((v, i) => `<text x="${pad + at(v)}" y="${size - 10}" text-anchor="${i === ticks.length - 1 ? "end" : "middle"}">${label(v)}</text>`).join("")}
      ${dots}
      <text x="${pad + 8}" y="20">simnet</text><text x="${pad + span}" y="${8 + span - 8}" text-anchor="end">mainnet</text>
    </svg>`;
  const caption = el("figcaption");
  caption.append(el("b", {}, `Subnet ${r.netuid}, ${r.name}`), `: ${r.uids} neurons, ${kind}, block ${r.block.toLocaleString("en")}. The largest difference is ${gap(r.steps)}.`);
  $("plot").append(caption);
}
const gap = (steps) => (steps < 0.005 ? "zero" : `${(steps / U16).toFixed(6)}, or ${steps.toFixed(2)} of the steps the chain rounds to`);

$("run-all").addEventListener("click", async () => {
  const place = $("all-verdict"), began = { at: 0 };
  for (const c of cells.values()) c.className = "";
  let worst = null, good = 0;
  const finished = await work($("run-all"), place, async () => {
    let n = 0;
    for (const [, , kind, file] of subnets) {
      const r = await ask("replay", [file]);
      began.at ||= performance.now();
      mark(r, n % 12 === 0, kind);
      if (r.steps <= 2.001) good++;
      if (!worst || r.steps > worst.steps) worst = { ...r, kind };
      place.textContent = `${++n} of ${subnets.length}`;
    }
    return true;
  });
  if (!finished) return;
  $("all-took").textContent = `${((performance.now() - began.at) / 1000).toFixed(0)} s`;
  mark(worst, true, worst.kind);
  place.replaceChildren(el("b", { className: good === subnets.length ? "good" : "bad" }, `${good} of ${subnets.length} match. `),
    `Consensus, incentive and dividends of every neuron are within two of the chain's rounding steps. The widest gap, on subnet ${worst.netuid}, is ${gap(worst.steps)}.`);
});
