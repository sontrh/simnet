"""Adversarial scenarios: run a subnet for many epochs with honest and dishonest actors, and measure who
gets paid.

A scenario is a list of groups. Validator groups have a stake and a policy that turns this epoch's
miner scores into weights; miner groups have a true quality, which honest validators measure with
noise. Every action goes through the bittensor 11 SDK (`SetWeights`, `subnets.metagraph`), so a policy
can be your own validator's weight-setting code.

Built-in policies:

- `honest`: weights are the validator's own noisy measurement of each miner.
- `copier`: sets the chain's current consensus as its weights, without measuring anything.
- `colluder`: puts all its weight on the miners of its `target` group.
- any `"package.module:function"`: your code, called with a `View`, returning `{uid: weight}` or None.

`active_epochs = N` on any validator group makes it stop setting weights after N epochs (a lazy
validator). Scenarios are usually written in TOML and run with `simnet run`; see scenarios/.
"""

from __future__ import annotations

import importlib
import random
import warnings
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import bittensor as bt

from .builder import _ok
from .chain import NETWORK, Chain

# Neurons that never set weights (the owner, miners) stop counting as active after this many blocks,
# so their staked emission does not dilute consensus. Warm-up covers it.
# Yuma 2 unless a scenario sets yuma_version (new subnets on the chain start on Yuma 3)
SCENARIO_DEFAULTS = {"activity_cutoff": 1000, "weights_rate_limit": 100, "tempo": 100, "yuma_version": 2}


@dataclass
class Group:
    name: str
    role: str  # "validator" or "miner"
    count: int = 1
    stake: float = 100.0  # validators: TAO staked on each
    policy: Any = "honest"  # validators: a built-in name, "package.module:function", or a callable
    noise: float = 0.05  # validators: standard deviation of their measurement of a miner's quality
    target: Optional[str] = None  # colluders: the miner group they favour
    active_epochs: Optional[int] = None  # validators: stop setting weights after this many epochs
    quality: Any = 0.5  # miners: one value, or one per miner
    uids: list[int] = field(default_factory=list)
    accounts: list = field(default_factory=list, repr=False)


@dataclass
class Scenario:
    name: str
    groups: list[Group]
    description: str = ""
    epochs: int = 60
    warmup: int = 30  # epochs left out of the averages while bonds (an EMA) and activity settle
    seed: int = 0
    drift: float = 0.0  # per-epoch random walk of miner quality (standard deviation)
    hyper: dict = field(default_factory=dict)
    expect: dict = field(default_factory=dict)  # {"copier.ratio": {"max": 1.0}, "spearman": {"min": 0.8}}

    @classmethod
    def from_dict(cls, data: dict) -> "Scenario":
        data = dict(data)
        groups = [Group(**g) for g in data.pop("group", data.pop("groups", []))]
        return cls(groups=groups, **data)

    @classmethod
    def load(cls, path: str) -> "Scenario":
        try:
            import tomllib
        except ModuleNotFoundError:  # Python 3.10
            import tomli as tomllib
        with open(path, "rb") as f:
            return cls.from_dict(tomllib.load(f))


@dataclass
class View:
    """What a validator policy sees each epoch."""

    epoch: int
    netuid: int
    uid: int
    client: Any  # bt.Subtensor connected to the simulated chain
    scores: dict[int, float]  # this validator's measurement of every miner, this epoch
    miners: list[int]
    targets: list[int]  # miner UIDs of the group's `target`, if any

    def metagraph(self):
        return self.client.subnets.metagraph(self.netuid)


def honest(view: View) -> dict[int, float]:
    return view.scores


def copier(view: View) -> Optional[dict[int, float]]:
    mg = view.metagraph()
    consensus = {u: float(mg.neuron(u).consensus) for u in view.miners}
    return consensus if any(consensus.values()) else None


def colluder(view: View) -> dict[int, float]:
    return {u: 1.0 for u in view.targets}


POLICIES: dict[str, Callable[[View], Optional[dict[int, float]]]] = {
    "honest": honest, "copier": copier, "colluder": colluder,
}


def resolve(policy) -> Callable[[View], Optional[dict[int, float]]]:
    if callable(policy):
        return policy
    if policy in POLICIES:
        return POLICIES[policy]
    module, _, name = policy.partition(":")
    if not name:
        raise ValueError(f"unknown policy {policy!r}: use one of {sorted(POLICIES)} or 'package.module:function'")
    return getattr(importlib.import_module(module), name)


@dataclass
class Result:
    scenario: Scenario
    rows: list[dict]  # one per group
    spearman: float  # rank correlation of miner quality and incentive, over all miners
    checks: list[tuple[str, float, str, bool]]  # (metric, value, bound, passed)
    epochs: list[dict]  # per-epoch incentive and dividends by uid, for plotting

    @property
    def passed(self) -> bool:
        return all(ok for *_, ok in self.checks)

    def metric(self, key: str) -> float:
        if key == "spearman":
            return self.spearman
        group, _, field_ = key.partition(".")
        for row in self.rows:
            if row["group"] == group:
                return row[field_]
        raise KeyError(f"no group {group!r} in scenario {self.scenario.name!r}")


def run(scenario: Scenario) -> Result:
    rng = random.Random(scenario.seed)
    chain = Chain()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        client = bt.Subtensor(network=NETWORK, substrate=chain)
    try:
        netuid = _setup(chain, client, scenario)
        return _simulate(chain, client, scenario, netuid, rng)
    finally:
        client.close()


def _setup(chain: Chain, client, scenario: Scenario) -> int:
    owner = chain.account("Owner", tao=chain.state.network_lock_cost / 1e9 + 100)
    netuid = _ok(client.execute(bt.RegisterSubnet(hotkey_ss58=owner.hotkey_ss58), owner), "register the subnet").data["netuid"]
    chain.state.subnets[netuid].hyper.update({**SCENARIO_DEFAULTS, **scenario.hyper})
    chain.advance(chain.state.start_call_delay)
    _ok(client.execute(bt.StartCall(netuid=netuid), owner), "start the subnet")

    subnet = chain.state.subnets[netuid]
    for g in scenario.groups:
        if g.role not in ("validator", "miner"):
            raise ValueError(f"group {g.name!r}: role must be 'validator' or 'miner'")
        for i in range(g.count):
            name = "".join(ch for ch in f"{g.name}{i}" if ch.isalnum())
            stake = g.stake if g.role == "validator" else 0
            acct = chain.account(name, tao=stake + 10)
            _ok(client.execute(bt.BurnedRegister(netuid=netuid, hotkey_ss58=acct.hotkey_ss58), acct), f"register {name}")
            if stake:
                _ok(client.execute(bt.AddStake(hotkey_ss58=acct.hotkey_ss58, netuid=netuid, amount_tao=stake), acct),
                    f"stake on {name}")
            g.uids.append(subnet.uid_of(acct.hotkey_ss58))
            g.accounts.append(acct)
    chain.advance(int(subnet.hyper["weights_rate_limit"]))  # registration counts as a weight update
    chain.advance_epoch(netuid)
    return netuid


def _simulate(chain: Chain, client, scenario: Scenario, netuid: int, rng: random.Random) -> Result:
    validators = [g for g in scenario.groups if g.role == "validator"]
    miner_groups = [g for g in scenario.groups if g.role == "miner"]
    by_name = {g.name: g for g in scenario.groups}
    miners = [u for g in miner_groups for u in g.uids]
    quality: dict[int, float] = {}
    for g in miner_groups:
        values = g.quality if isinstance(g.quality, list) else [g.quality] * g.count
        if len(values) != g.count:
            raise ValueError(f"group {g.name!r}: {g.count} miners but {len(values)} quality values")
        quality.update(zip(g.uids, (float(v) for v in values)))

    history = []
    for e in range(scenario.epochs):
        if scenario.drift:
            for u in quality:
                quality[u] = min(1.0, max(0.0, quality[u] + rng.gauss(0, scenario.drift)))
        for g in validators:
            policy = resolve(g.policy)
            targets = by_name[g.target].uids if g.target else []
            for uid, acct in zip(g.uids, g.accounts):
                if g.active_epochs is not None and e >= g.active_epochs:
                    continue
                scores = {u: max(0.0, quality[u] + rng.gauss(0, g.noise)) for u in miners}
                weights = policy(View(e, netuid, uid, client, scores, miners, targets))
                weights = {u: w for u, w in (weights or {}).items() if w > 0}
                if not weights:
                    continue
                uids = sorted(weights)
                _ok(client.execute(bt.SetWeights(netuid=netuid, uids=uids, weights=[weights[u] for u in uids]), acct),
                    f"set weights for {acct.name}")
        chain.advance_epoch(netuid)
        mg = client.subnets.metagraph(netuid)
        history.append({
            "epoch": e,
            "quality": dict(quality),
            "incentive": {n.uid: float(n.incentive) for n in mg},
            "dividends": {n.uid: float(n.dividends) for n in mg},
            "stake": {n.uid: float(n.total_stake.alpha) for n in mg},
            "emission": {n.uid: float(n.emission.alpha) if hasattr(n.emission, "alpha") else float(n.emission) for n in mg},
        })

    window = history[scenario.warmup:] or history
    mean = lambda key, uids: sum(sum(h[key].get(u, 0.0) for u in uids) for h in window) / len(window)
    all_validators = [u for g in validators for u in g.uids]
    rows = []
    for g in scenario.groups:
        if g.role == "validator":
            share = mean("dividends", g.uids) / max(1e-12, mean("dividends", all_validators))
            stake_share = (sum(sum(h["stake"][u] for u in g.uids) / sum(h["stake"][u] for u in all_validators) for h in window)
                           / len(window))
            policy = g.policy if isinstance(g.policy, str) else getattr(g.policy, "__name__", "custom")
            rows.append({"group": g.name, "role": "validator", "count": g.count, "policy": policy,
                         "share": share, "fair": stake_share, "ratio": share / stake_share if stake_share else 0.0,
                         "alpha": sum(sum(h["emission"][u] for u in g.uids) for h in window)})
        else:
            share = mean("incentive", g.uids)
            q_share = (sum(sum(h["quality"][u] for u in g.uids) / max(1e-12, sum(h["quality"].values())) for h in window)
                       / len(window))
            rows.append({"group": g.name, "role": "miner", "count": g.count, "policy": "",
                         "share": share, "fair": q_share, "ratio": share / q_share if q_share else 0.0,
                         "alpha": sum(sum(h["emission"][u] for u in g.uids) for h in window)})

    avg_q = [sum(h["quality"][u] for h in window) / len(window) for u in miners]
    avg_i = [sum(h["incentive"][u] for h in window) / len(window) for u in miners]
    result = Result(scenario, rows, spearman(avg_q, avg_i), [], history)
    for key, bound in scenario.expect.items():
        value = result.metric(key)
        if "min" in bound:
            result.checks.append((key, value, f">= {bound['min']}", value >= bound["min"]))
        if "max" in bound:
            result.checks.append((key, value, f"<= {bound['max']}", value <= bound["max"]))
    return result


def spearman(xs: list[float], ys: list[float]) -> float:
    """Spearman rank correlation, with ties given their average rank."""
    if len(xs) < 2:
        return 1.0

    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r

    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = sum((a - mx) ** 2 for a in rx) ** 0.5
    sy = sum((b - my) ** 2 for b in ry) ** 0.5
    return cov / (sx * sy) if sx and sy else 0.0
