"""What the page's three buttons run. Everything here goes through the installed simnet and bittensor."""

import contextlib
import importlib
import io
import json
import os
import re
import sys
import time
import warnings

import bittensor as bt
import simnet
from bittensor.executor import Executor
from simnet import chain as chain_module
from simnet import replay as replay_module
from simnet import scenarios
from simnet.state import U16_MAX

warnings.simplefilter("ignore", UserWarning)

NAMES = {
    "register_network": "register subnet", "start_call": "start subnet", "register_limit": "register",
    "add_stake_limit": "add stake", "add_stake": "add stake", "serve_axon": "serve axon",
    "set_mechanism_weights": "set weights", "set_weights": "set weights",
    "commit_timelocked_mechanism_weights": "commit sealed weights", "set_commitment": "publish commitment",
}


class Tape:
    """Records what the chain does while a test runs: every call it accepts or refuses, every epoch."""

    def __init__(self):
        self.events, self.names, self.building = [], {}, False

    def __enter__(self):
        tape = self
        self._execute, self._account, self._run = chain_module.Chain._execute, chain_module.Chain.account, chain_module.epoch.run
        self._build, self._submit = simnet.build_subnet, Executor.execute

        async def execute(chain, call, signer):
            result = await tape._execute(chain, call, signer)
            why = "" if result.success else str(result.message)
            tape.events.append({
                "kind": "call", "block": chain.state.block, "who": tape.names.get(signer, signer[:6]),
                "what": NAMES.get(call.function, call.function), "ok": bool(result.success),
                "why": why, "setup": tape.building,
            })
            return result

        def account(chain, name, tao=0):
            acct = tape._account(chain, name, tao)
            tape.names[acct.ss58] = tape.names[acct.hotkey_ss58] = re.sub(r"(\D)(\d+)$", r"\1 \2", name).lower()
            return acct

        def run(state, subnet):
            out = tape._run(state, subnet)
            tape.events.append({
                "kind": "epoch", "block": state.block, "setup": tape.building,
                "sealed": len(subnet.timelocked),
                "paid": [[tape.names.get(x.hotkey, f"uid {x.uid}"), round(x.incentive / U16_MAX, 3)]
                         for x in subnet.neurons if "miner" in tape.names.get(x.hotkey, "")],
            })
            return out

        def build(*args, **kwargs):
            tape.building = True
            try:
                return tape._build(*args, **kwargs)
            finally:
                tape.building = False

        async def submit(executor, intent, wallet, **kwargs):
            """The SDK checks a call before sending it: what it refuses itself never reaches the chain."""
            try:
                return await tape._submit(executor, intent, wallet, **kwargs)
            except bt.ChainError as error:
                what = re.sub(r"(?<!^)([A-Z])", r" \1", type(intent).__name__).lower()
                tape.events.append({"kind": "call", "block": executor.substrate.state.block, "ok": False,
                                    "who": tape.names.get(wallet.hotkey.ss58_address, "?"), "what": what,
                                    "why": str(error), "setup": tape.building})
                raise

        chain_module.Chain._execute, chain_module.Chain.account, chain_module.epoch.run = execute, account, run
        simnet.build_subnet, Executor.execute = build, submit
        return self

    def __exit__(self, *exc):
        chain_module.Chain._execute, chain_module.Chain.account = self._execute, self._account
        chain_module.epoch.run, simnet.build_subnet, Executor.execute = self._run, self._build, self._submit


class Failure:
    """A pytest plugin that keeps the first failure's message and the line of the user's file it came from."""

    message, line = "", 0

    def pytest_exception_interact(self, node, call, report):
        if self.message:
            return
        error = call.excinfo.value
        self.message = f"{type(error).__name__}: {str(error).splitlines()[0] if str(error) else ''}"
        for entry in call.excinfo.traceback:
            if str(entry.path).endswith("test_yours.py"):
                self.line = entry.lineno + 1


def test(code: str, extra: str = "{}") -> str:
    """Run `code` with pytest, and return its output and the chain's record."""
    import pytest

    try:
        compile(code, "test_yours.py", "exec")
    except SyntaxError as error:
        return json.dumps({"passed": False, "output": "", "events": [], "seconds": 0, "line": error.lineno or 0,
                           "message": f"{type(error).__name__}: {error.msg}"})

    folder = "/tmp/yours"
    os.makedirs(folder, exist_ok=True)
    for name, text in {"test_yours.py": code, **json.loads(extra)}.items():
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        module = name.removesuffix(".py").replace("/", ".")
        for loaded in [m for m in sys.modules if m == module or m.startswith(module.split(".")[0] + ".")]:
            del sys.modules[loaded]
    importlib.invalidate_caches()
    if folder not in sys.path:
        sys.path.insert(0, folder)
    out, failure = io.StringIO(), Failure()
    started = time.perf_counter()
    with Tape() as tape, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        status = pytest.main(["-q", "--no-header", "--color=no", "--tb=short", "-W", "ignore", "-p", "no:cacheprovider",
                              "--rootdir", folder, os.path.join(folder, "test_yours.py")], plugins=[failure])
    return json.dumps({"passed": int(status) == 0, "output": out.getvalue().strip(), "events": tape.events,
                       "message": failure.message or (
                           "" if int(status) == 0 else "pytest found no test: name one test_something" if int(status) == 5 else "see pytest's output"),
                       "line": failure.line, "seconds": time.perf_counter() - started})


MINERS = {"name": "miners", "role": "miner", "count": 8, "quality": [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2]}
HONEST = {"name": "honest", "role": "validator", "count": 4}


def _run(scenario, tick):
    """`scenarios.run`, reporting each epoch as it is computed."""
    original = chain_module.epoch.run
    done = 0

    def run(state, subnet):
        nonlocal done
        out = original(state, subnet)
        done += 1
        tick(done - 1, scenario.epochs)
        return out

    chain_module.epoch.run = run
    try:
        return scenarios.run(scenario)
    finally:
        chain_module.epoch.run = original


def collude(percent: int, tick=lambda *a: None) -> str:
    """Colluders holding `percent` of the validators' stake put all their weight on their own weak miner."""
    started = time.perf_counter()
    stake = 400 * percent / (100 - percent)
    scenario = scenarios.Scenario.from_dict({
        "name": "collude", "epochs": 20, "warmup": 10,
        "group": [HONEST, {"name": "cartel", "role": "validator", "stake": stake, "policy": "colluder", "target": "friend"},
                  MINERS, {"name": "friend", "role": "miner", "quality": 0.1}]})
    result = _run(scenario, tick)
    window = result.epochs[scenario.warmup:]
    friend = next(g for g in scenario.groups if g.name == "friend").uids[0]
    miners = next(g for g in scenario.groups if g.name == "miners").uids
    total = sum(MINERS["quality"]) + 0.1
    pay = lambda u: sum(h["incentive"][u] for h in window) / len(window)
    bars = [{"name": f"miner {i}", "fair": q / total, "paid": pay(u), "friend": False}
            for i, (u, q) in enumerate(zip(miners, MINERS["quality"]))]
    bars.append({"name": "their miner", "fair": 0.1 / total, "paid": pay(friend), "friend": True})
    return json.dumps({"bars": bars, "history": [h["incentive"][friend] for h in result.epochs], "warmup": scenario.warmup,
                       "seconds": time.perf_counter() - started})


def replay(path: str) -> str:
    """One captured mainnet epoch: the chain's results and simnet's, neuron by neuron."""
    started = time.perf_counter()
    r = replay_module.replay(path)
    span = 256
    points = {k: [[round(a, 6), round(b, 6)] for a, b in list(zip(r.chain[k], r.simulated[k]))[: span if k == "consensus" else None]
                  if a or b] for k in r.chain}
    return json.dumps({"netuid": r.netuid, "name": r.name, "block": r.epoch_block, "uids": r.uids, "notes": r.notes,
                       "error": r.error, "steps": round(max(r.error.values()) * U16_MAX, 2), "points": points,
                       "seconds": time.perf_counter() - started})


def about() -> str:
    from importlib.metadata import version

    return json.dumps({"bittensor": bt.__version__, "simnet": version("bittensor-simnet"),
                       "core": version("bittensor-core"), "python": sys.version.split()[0]})
