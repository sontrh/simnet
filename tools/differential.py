"""Run one scripted subnet on simnet and on a real development node, and diff what happened.

    python tools/differential.py [ws://127.0.0.1:9944] [--report differential.md]

The script registers and starts a subnet, registers validators and miners, stakes, serves, sets
weights, runs epochs and publishes commitments, with calls the chain should refuse mixed in (wrong origin,
too early, out of bounds, already done). Each call's outcome, "ok" or the chain's error name, is recorded on
both chains and compared. Then the node's last epoch is captured (tools/capture_epochs.py) and
replayed through simnet's epoch, which must match to within two u16 steps.

The node must be a development chain whose sudo key is //Alice, such as the official localnet image
(ghcr.io/raofoundation/subtensor-localnet). Without an endpoint, only simnet runs.
Exits 1 if any outcome differs or the replay misses.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import pathlib
import sys
import tempfile
import time
from dataclasses import dataclass, field

import bittensor as bt

import simnet
from simnet import Account, replay
from simnet.calls import weights_hash

ROOT = pathlib.Path(__file__).resolve().parent.parent
STORAGE = bt.storage.SubtensorModule
START_CALL_DELAY = 100  # blocks; long enough that the early start call is refused even on a fast node
TEMPO = 20
CR_TEMPO = 60


@dataclass
class Run:
    backend: str
    steps: list[tuple[str, str]] = field(default_factory=list)  # (label, outcome)
    netuid: int = 0
    neurons: list[dict] = field(default_factory=list)  # per UID, after the last epoch


class Backend:
    """What differs between the two chains: how time passes. Everything else goes through the SDK."""

    def __init__(self, endpoint: str | None):
        self.endpoint = endpoint
        if endpoint is None:
            self.chain = simnet.Chain()
            self.chain.account("Alice", tao=1_000_000)
            self.client = bt.Subtensor(network=simnet.NETWORK, substrate=self.chain)
            self.name = "simnet"
        else:
            self.client = bt.Subtensor(network=endpoint, fallback_endpoints=[], archive_endpoints=[])
            self.name = "node"
            sudo = self.client.query(bt.storage.Sudo.Key)
            if sudo != Account("Alice").ss58:
                raise SystemExit(f"{endpoint}: the sudo key is not //Alice; refusing to run on a non-development chain")

    def wait_until(self, block: int) -> None:
        if self.endpoint is None:
            self.chain.advance(max(0, block - self.chain.state.block))
            return
        while self.client.block < block:
            time.sleep(0.25)

    def epoch(self, netuid: int) -> None:
        if self.endpoint is None:
            self.chain.advance_epoch(netuid)
            return
        before = self.client.query(STORAGE.LastMechansimStepBlock, [netuid])
        deadline = time.monotonic() + 120
        while self.client.query(STORAGE.LastMechansimStepBlock, [netuid]) == before:
            if time.monotonic() > deadline:
                raise SystemExit(f"no epoch on netuid {netuid} within 120 s")
            time.sleep(0.25)


def outcome(fn) -> tuple[str, object]:
    """'ok', or the error name from the chain or from the SDK's preflight, and the result."""
    try:
        result = fn()
    except simnet.NotSimulated as e:
        return f"not simulated: {e.what}", None
    except bt.BittensorError as e:
        code = getattr(e, "code", None)
        print(f"      ({type(e).__name__}: {str(e)[:300]})")
        return f"refused by the SDK: {getattr(e, 'name', None) or getattr(code, 'value', None) or type(e).__name__}", None
    if result.success:
        return "ok", result
    print(f"      ({result.message[:300]})")
    return (result.error.name if result.error is not None and result.error.name else result.message), result


def script(b: Backend) -> Run:
    run = Run(b.name)
    c = b.client
    alice = Account("Alice")
    owner, outsider = Account("DiffOwner"), Account("DiffOutsider")
    validators = [Account("DiffValidator1"), Account("DiffValidator2")]
    miners = [Account(f"DiffMiner{i}") for i in (1, 2, 3)]

    def step(label: str, fn):
        result = outcome(fn)
        run.steps.append((label, result[0]))
        print(f"  [{b.name}] {label:<58} {result[0]}")
        return result[1]

    def execute(label, intent, wallet):
        return step(label, lambda: c.execute(intent, wallet))

    def register(label, account, netuid, limit_tao=1_000):
        # Straight through the seam, unshielded: the SDK insists on MEV Shield for registration, which
        # waits on finality the two-node localnet lags on.
        call = c.compose(bt.calls.SubtensorModule.register_limit(
            netuid=netuid, hotkey=account.hotkey_ss58, limit_price=int(limit_tao * simnet.RAO)))
        return step(label, lambda: c._call(c._client._substrate.submit(call, account.coldkey)))

    def root(label, call):
        return step(label, lambda: c.submit_call(bt.calls.Sudo.sudo(call=c.compose(call)), alice))

    A = bt.calls.AdminUtils
    for account, tao in ((owner, 5_000), (outsider, 100), *((v, 2_000) for v in validators), *((m, 100) for m in miners)):
        execute(f"fund {account.name}", bt.Transfer(dest_ss58=account.ss58, amount_tao=tao), alice)
    step("outsider calls sudo", lambda: c.submit_call(bt.calls.Sudo.sudo(call=c.compose(A.sudo_set_start_call_delay(delay=1))), outsider))
    root("root: start call delay", A.sudo_set_start_call_delay(delay=START_CALL_DELAY))
    for fn, arg in ((A.sudo_set_network_rate_limit, "rate_limit"), (A.sudo_set_tx_rate_limit, "tx_rate_limit"),
                    (A.sudo_set_owner_hparam_rate_limit, "epochs"), (A.sudo_set_admin_freeze_window, "window")):
        root(f"root: {fn.__name__} 0", fn(**{arg: 0}))

    execute("start call on a subnet that does not exist", bt.StartCall(netuid=999), outsider)
    result = execute("register subnet", bt.RegisterSubnet(hotkey_ss58=owner.hotkey_ss58), owner)
    netuid = int(result.data.get("netuid") or max(s.netuid for s in c.subnets.all()))
    run.netuid = netuid
    registered = c.block
    execute("start call too early", bt.StartCall(netuid=netuid), owner)
    execute("start call by a non-owner", bt.StartCall(netuid=netuid), outsider)
    execute("stake before the subnet starts", bt.AddStake(hotkey_ss58=owner.hotkey_ss58, netuid=netuid, amount_tao=10), validators[0])
    register("register below the current price", validators[0], netuid, limit_tao=0)
    for account in validators + miners:
        register(f"register {account.name}", account, netuid)
    register("register the same hotkey again", validators[0], netuid)
    execute("set weights right after registering", bt.SetWeights(netuid=netuid, uids=[3, 4, 5], weights=[1, 1, 1]), validators[0])

    step("owner sets tempo below MinTempo", lambda: c.submit_call(A.sudo_set_tempo(netuid=netuid, tempo=TEMPO), owner))
    execute("outsider sets immunity period", bt.SetHyperparameter(netuid=netuid, name="immunity_period", value=100), outsider)
    execute("owner disables commit-reveal", bt.SetHyperparameter(netuid=netuid, name="commit_reveal_weights_enabled", value=False), owner)
    step("owner sets weights rate limit (root only)", lambda: c.submit_call(A.sudo_set_weights_set_rate_limit(netuid=netuid, weights_set_rate_limit=0), owner))
    root("root: tempo", A.sudo_set_tempo(netuid=netuid, tempo=TEMPO))
    root("root: weights rate limit 0", A.sudo_set_weights_set_rate_limit(netuid=netuid, weights_set_rate_limit=0))

    b.wait_until(registered + START_CALL_DELAY + 1)
    execute("start call", bt.StartCall(netuid=netuid), owner)
    execute("start call again", bt.StartCall(netuid=netuid), owner)
    for v, tao in zip(validators, (500, 200)):
        execute(f"stake {tao} TAO on {v.name}", bt.AddStake(hotkey_ss58=v.hotkey_ss58, netuid=netuid, amount_tao=tao, slippage_protection=False), v)
    execute("stake on a hotkey that does not exist", bt.AddStake(hotkey_ss58=outsider.hotkey_ss58, netuid=netuid, amount_tao=10), outsider)
    for i, m in enumerate(miners):
        execute(f"serve axon {m.name}", bt.ServeAxon(netuid=netuid, ip=f"10.0.0.{i + 1}", port=8091), m)
    execute("serve axon again at once", bt.ServeAxon(netuid=netuid, ip="10.0.0.1", port=8092), miners[0])

    b.epoch(netuid)  # validator permits
    by_hotkey = {n.hotkey: n.uid for n in c.subnets.metagraph(netuid)}
    m_uids = [by_hotkey.get(m.hotkey_ss58, 1000 + i) for i, m in enumerate(miners)]  # 1000+: not registered
    execute("miner without a permit sets weights", bt.SetWeights(netuid=netuid, uids=m_uids[1:], weights=[1, 1]), miners[0])
    execute("unregistered hotkey sets weights", bt.SetWeights(netuid=netuid, uids=m_uids, weights=[1, 1, 1]), outsider)
    execute("validator 1 sets weights", bt.SetWeights(netuid=netuid, uids=m_uids, weights=[0.5, 0.3, 0.2]), validators[0])
    execute("validator 2 sets weights", bt.SetWeights(netuid=netuid, uids=m_uids[:2], weights=[0.6, 0.4]), validators[1])
    for _ in range(3):
        b.epoch(netuid)
    commit_reveal(b, step, execute, root, netuid, validators[0], owner, m_uids)

    mg = c.subnets.metagraph(netuid)
    names = {a.hotkey_ss58: a.name for a in [owner, *validators, *miners]}
    run.neurons = [{"uid": n.uid, "who": names.get(n.hotkey, n.hotkey), "permit": bool(n.validator_permit),
                    "consensus": float(n.consensus), "incentive": float(n.incentive), "dividends": float(n.dividends)}
                   for n in mg]
    commitments(b, step, netuid, miners[0], miners[1], outsider)
    return run


def commit_reveal(b: Backend, step, execute, root, netuid: int, validator: Account, owner: Account, m_uids: list[int]) -> None:
    """Commit-reveal by hash, whose timing depends on epochs alone, then one timelocked commit."""
    c = b.client
    SM = bt.calls.SubtensorModule
    values, salt = [65535, 30000, 1], [11, 22, 33]

    def signed(label, call):
        return step(label, lambda: c.submit_call(call, validator, signer="hotkey"))

    def reveal(label, salt=salt):
        return signed(label, SM.reveal_weights(netuid=netuid, uids=m_uids, values=values, salt=salt, version_key=0))

    sealed = "0x" + weights_hash(validator.hotkey_ss58, netuid, m_uids, values, salt, 0).hex()
    commit = bt.CommitWeightHash(netuid=netuid, commit_hash=sealed)
    execute("commit with commit-reveal off", commit, validator)
    # a tempo long enough that a few calls fit well inside one epoch
    root("root: tempo for commit-reveal", bt.calls.AdminUtils.sudo_set_tempo(netuid=netuid, tempo=CR_TEMPO))
    execute("owner enables commit-reveal", bt.SetHyperparameter(netuid=netuid, name="commit_reveal_weights_enabled", value=True), owner)
    signed("plain weights with commit-reveal on", SM.set_weights(netuid=netuid, dests=m_uids, weights=values, version_key=0))
    b.epoch(netuid)
    reveal("reveal without a commit")
    execute("commit a hash", commit, validator)
    reveal("reveal in the epoch of the commit")
    reveal("reveal with another salt", [1])
    b.epoch(netuid)
    reveal("reveal in the next epoch")
    row = dict(c.query(STORAGE.Weights, [netuid, c.query(STORAGE.Uids, [netuid, validator.hotkey_ss58])]))
    step("revealed weights are the committed ones", lambda: Same(row == dict(zip(m_uids, values))))
    execute("commit a hash again", commit, validator)
    b.epoch(netuid)
    b.epoch(netuid)
    reveal("reveal one epoch too late")
    execute("set weights as a timelocked commit", bt.SetWeights(netuid=netuid, uids=m_uids, weights=[0.5, 0.3, 0.2]), validator)
    index = lambda: int(c.query(STORAGE.SubnetEpochIndex, [netuid]))
    last = lambda: int(c.query(STORAGE.LastEpochBlock, [netuid]))
    before = (index(), last())
    b.epoch(netuid)
    step("an epoch is one tempo long", lambda: Same((last() - before[1]) == (index() - before[0]) * CR_TEMPO))


def commitments(b: Backend, step, netuid: int, miner: Account, other: Account, outsider: Account) -> None:
    """What hotkeys publish on a subnet."""
    c = b.client

    def publish(label, who, *fields, on=netuid):
        return step(label, lambda: c.submit_call(bt.calls.Commitments.set_commitment(on, {"fields": list(fields)}), who, signer="hotkey"))

    def stored(who):
        return c.query(bt.storage.Commitments.CommitmentOf, [netuid, who.hotkey_ss58])

    publish("publish two text fields", miner, {"Raw5": b"hello"}, {"Raw6": b" world"})
    step("they are stored as sent", lambda: Same(
        {k: v for k, v in stored(miner).items() if k != "block"}
        == {"deposit": 0, "info": {"fields": [{"Raw5": "0x" + b"hello".hex()}, {"Raw6": "0x" + b" world".hex()}]}}))
    digest = "0x" + "ab" * 32
    publish("publish a SHA-256 in their place", miner, {"Sha256": digest})
    step("only the SHA-256 is stored", lambda: Same(stored(miner)["info"]["fields"] == [{"Sha256": digest}]))
    publish("unregistered hotkey publishes", outsider, {"Raw1": b"x"})
    publish("publish on a subnet that does not exist", miner, {"Raw1": b"x"}, on=999)
    publish("publish a field only the chain may write", miner, {"TimelockRevealFailed": {"encrypted": b"x", "reveal_round": 1}})
    big = [{"BigRaw": b"x" * 512}] * 3
    b.epoch(netuid)  # the space limit is per epoch: start at the beginning of one
    publish("publish 1,536 bytes", other, *big)
    step("they read back as text", lambda: Same(stored(other)["info"]["fields"] == [{"BigRaw": "x" * 512}] * 3))
    publish("publish 1,536 bytes again", other, *big)
    publish("publish past 3,100 bytes in one epoch", other, {"Raw1": b"x"})
    sealed = bt.timelock.encrypt("later", "1h")
    publish("publish a timelocked field", miner, {"TimelockEncrypted": {"encrypted": sealed.encrypted, "reveal_round": sealed.reveal_round}})
    step("it is stored sealed", lambda: Same(stored(miner)["info"]["fields"] == [
        {"TimelockEncrypted": {"encrypted": "0x" + sealed.encrypted.hex(), "reveal_round": sealed.reveal_round}}]))


@dataclass
class Same:
    """A comparison, in the shape `outcome` reads."""

    success: bool
    message: str = "different"
    error: None = None


def capture_and_replay(endpoint: str, netuid: int, out: pathlib.Path) -> replay.Replay | None:
    spec = importlib.util.spec_from_file_location("capture_epochs", ROOT / "tools" / "capture_epochs.py")
    capture_epochs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(capture_epochs)

    async def grab():
        async with bt.Client(endpoint, fallback_endpoints=[], archive_endpoints=[]) as client:
            return await capture_epochs.capture(client._substrate, netuid, await client.block())

    snap = asyncio.run(grab())
    if snap is None:
        return None
    path = out / f"localnet-sn{netuid}-{snap['epoch_block']}.json"
    path.write_text(json.dumps(snap, separators=(",", ":")) + "\n")
    return replay.replay(str(path))


def markdown(runs: list[Run], mismatches: list[str], rep: replay.Replay | None, image: str) -> str:
    sim, node = runs
    lines = ["# Differential run: simnet against a real node", "",
             f"The same script ran on simnet and on `{image}`, through the same bittensor SDK calls",
             f"({time.strftime('%Y-%m-%d', time.gmtime())}, `tools/differential.py`, run in CI on every push).", "",
             f"- Call outcomes that differ: **{len(mismatches)} of {len(sim.steps)}**"]
    if rep is not None:
        worst = max(rep.error.values())
        lines.append(f"- The node's last epoch (block {rep.epoch_block}) replayed through simnet: largest error "
                     f"{worst:.5f} (consensus {rep.error['consensus']:.5f}, incentive {rep.error['incentive']:.5f}, "
                     f"dividends {rep.error['dividends']:.5f})")
    lines += ["", "| step | simnet | node | |", "|---|---|---|---|"]
    for (label, a), (_, bb) in zip(sim.steps, node.steps):
        lines.append(f"| {label} | {a} | {bb} | {'' if a == bb else 'DIFFERS'} |")
    lines += ["", "After the last epoch (stake differs by design: simnet stakes one TAO as one alpha, the node prices it",
              "through the subnet's pool, so values may differ while the pattern should not):", "",
              "| UID | who | permit (simnet / node) | incentive | dividends |", "|---:|---|---|---|---|"]
    for a, bb in zip(sim.neurons, node.neurons):
        lines.append(f"| {a['uid']} | {a['who']} | {a['permit']} / {bb['permit']} | {a['incentive']:.4f} / {bb['incentive']:.4f} "
                     f"| {a['dividends']:.4f} / {bb['dividends']:.4f} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("endpoint", nargs="?", help="a development node's websocket, e.g. ws://127.0.0.1:9944")
    p.add_argument("--report", help="write the Markdown report here")
    p.add_argument("--image", default="subtensor-localnet", help="the node's image, for the report")
    p.add_argument("--out", default=tempfile.mkdtemp(prefix="simnet-diff-"), help="where to keep the epoch capture")
    a = p.parse_args()

    print("simnet:")
    runs = [script(Backend(None))]
    if a.endpoint is None:
        return 0
    print(f"node {a.endpoint}:")
    runs.append(script(Backend(a.endpoint)))

    sim, node = runs
    mismatches = [f"{label}: simnet {x}, node {y}" for (label, x), (_, y) in zip(sim.steps, node.steps) if x != y]
    if len(sim.steps) != len(node.steps):
        mismatches.append(f"step count: simnet {len(sim.steps)}, node {len(node.steps)}")
    for x, y in zip(sim.neurons, node.neurons):
        if x["permit"] != y["permit"] or (x["incentive"] > 0) != (y["incentive"] > 0):
            mismatches.append(f"UID {x['uid']} ({x['who']}): permit or paid/unpaid differs")

    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        rep = capture_and_replay(a.endpoint, node.netuid, out)
    except Exception as e:  # report the call diff even if the capture fails
        print(f"capture failed: {type(e).__name__}: {e}")
        rep = None
    replay_ok = rep is not None and all(v <= 2 / simnet.state.U16_MAX for v in rep.error.values())

    print()
    for m in mismatches:
        print("DIFFERS", m)
    print("replay:", "no capture" if rep is None else {k: round(v, 6) for k, v in rep.error.items()})
    if a.report:
        pathlib.Path(a.report).write_text(markdown(runs, mismatches, rep, a.image))
        print(f"report: {a.report}")
    return 0 if not mismatches and replay_ok else 1


if __name__ == "__main__":
    sys.exit(main())
