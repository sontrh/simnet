"""Replay real epochs through simnet's epoch and measure how far its results are from the chain's.

A capture (tools/capture_epochs.py) holds a subnet's state just before an epoch on a live network
(stake, weights, bonds, permits, hyperparameters) and the consensus, incentive and dividends the chain
computed in that epoch. `replay` rebuilds the state in simnet, runs `epoch.run`, and returns the
error per quantity.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from . import epoch
from .state import U16_MAX, Neuron, State, Subnet

FIXED_ONE = 2 ** 64  # TaoWeight is a U64F64 fraction


@dataclass
class Replay:
    path: str
    netuid: int
    name: str
    epoch_block: int
    uids: int
    validators: int  # rows of weights that counted
    notes: list[str]
    error: dict[str, float]  # max absolute error per quantity, as fractions of 1
    simulated: dict[str, list[float]]
    chain: dict[str, list[float]]


def load(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def build(snap: dict) -> tuple[State, Subnet]:
    before, hyper = snap["before"], snap["hyper"]
    netuid = snap["netuid"]
    state = State(block=snap["epoch_block"])
    state.stake_threshold = int(snap["stake_threshold"])
    subnet = Subnet(netuid=netuid, owner_hotkey=snap.get("owner_hotkey", ""), owner_coldkey="", registered_at=0)
    subnet.started = True
    for key in ("kappa", "bonds_moving_avg", "activity_cutoff", "max_validators", "tempo"):
        subnet.hyper[key] = hyper[key]
    subnet.hyper["epoch_consensus"] = int(hyper.get("epoch_consensus", 0))
    tao_weight = int(snap["tao_weight"]) / FIXED_ONE
    for uid, hotkey in enumerate(before["hotkeys"]):
        subnet.neurons.append(Neuron(uid, hotkey, f"cold-{uid}", registered_at=before["block_at_registration"][uid],
                                     last_update=before["last_update"][uid],
                                     validator_permit=bool(before["validator_permit"][uid])))
        weight = before["alpha_stake"][uid] + before["tao_stake"][uid] * tao_weight
        if weight:
            state.stake[(hotkey, f"cold-{uid}", netuid)] = int(weight)
    subnet.weights = {int(i): {int(j): int(w) for j, w in row} for i, row in before["weights"].items()}
    subnet.bonds = {int(i): {int(j): int(b) for j, b in row} for i, row in before["bonds"].items()}
    state.subnets[netuid] = subnet
    return state, subnet


def replay(path: str) -> Replay:
    snap = load(path)
    state, subnet = build(snap)
    out = epoch.run(state, subnet)
    after = snap["after"]
    chain = {
        "consensus": [v / U16_MAX for v in after["consensus"]],
        "incentive": [v / U16_MAX for v in after["incentives"]],
        "dividends": [v / U16_MAX for v in after["dividends"]],
    }
    simulated = {k: out[k] for k in chain}
    # The chain reports no consensus above UID 255 (incentive there still matches), so compare below it.
    # Null consensus reports none at all, as simnet does.
    span = {"consensus": min(len(chain["consensus"]), 256)}
    error = {k: max((abs(a - b) for a, b in list(zip(simulated[k], chain[k]))[: span.get(k)]), default=0.0) for k in chain}
    hyper = snap["hyper"]
    notes = []
    if int(hyper.get("epoch_consensus", 0)) == 1:
        notes.append("Null consensus")
    else:
        if len(subnet.neurons) > 256:
            notes.append("consensus compared for UIDs 0-255: the chain reports none above")
        if hyper.get("liquid_alpha_enabled"):
            notes.append("liquid alpha (bonds not modelled)")
        if int(hyper.get("yuma_version", 2)) >= 3:
            notes.append("Yuma 3 (bonds not modelled)")
    counted = sum(1 for i in subnet.weights if bool(snap["before"]["validator_permit"][i]))
    return Replay(path, snap["netuid"], snap.get("name", ""), snap["epoch_block"], len(subnet.neurons), counted,
                  notes, error, simulated, chain)


def markdown(results: list[Replay]) -> str:
    def ok(r, k, limit):
        return r.error[k] <= limit
    bonds_modelled = [r for r in results if not r.notes or all("bonds" not in n for n in r.notes)]
    lines = [
        "# Epoch replay against mainnet",
        "",
        f"{len(results)} real epochs, captured with `tools/capture_epochs.py` and replayed with `simnet replay`. For each",
        "subnet, simnet is given the chain's state one block before the epoch (stake, weights, bonds, permits,",
        "hyperparameters) and runs its own epoch; the table shows the largest difference from what the chain computed,",
        "for any UID, as a fraction of 1 (u16 values divided by 65535).",
        "",
        f"- Consensus and incentive within 0.002: **{sum(ok(r, 'consensus', 2e-3) and ok(r, 'incentive', 2e-3) for r in results)} "
        f"of {len(results)}** subnets.",
        f"- Dividends within 0.005 where simnet models them (Yuma 2 without liquid alpha, and Null): "
        f"**{sum(ok(r, 'dividends', 5e-3) for r in bonds_modelled)} of {len(bonds_modelled)}**.",
        "",
        "| netuid | name | block | UIDs | weight rows | consensus | incentive | dividends | notes |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in sorted(results, key=lambda r: r.netuid):
        lines.append(f"| {r.netuid} | {r.name} | {r.epoch_block} | {r.uids} | {r.validators} | {r.error['consensus']:.4f} "
                     f"| {r.error['incentive']:.4f} | {r.error['dividends']:.4f} | {'; '.join(r.notes)} |")
    return "\n".join(lines) + "\n"
