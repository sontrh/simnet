"""Capture real epochs from a live network: the state just before a subnet's epoch and its results.

    python tools/capture_epochs.py [--network finney] [--netuids 1 2 3] [--count 8]

For each subnet, reads the block of its last epoch E, then the metagraph, weights, bonds and
hyperparameters at E-1 and the metagraph at E. Public lite nodes keep about 256 blocks of state, so
only subnets whose epoch ran in the last few minutes can be captured. Writes one JSON file per epoch
to tests/fixtures/epochs/, for `simnet replay`. Read-only; needs no key.
"""

import argparse
import asyncio
import json
import pathlib

import bittensor as bt

OUT = pathlib.Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "epochs"
BEFORE = ("hotkeys", "last_update", "block_at_registration", "alpha_stake", "tao_stake", "total_stake", "validator_permit")
AFTER = ("incentives", "consensus", "dividends", "validator_permit", "active")
HYPER = ("kappa", "bonds_moving_avg", "activity_cutoff", "max_validators", "tempo", "liquid_alpha_enabled",
         "alpha_high", "alpha_low", "commit_reveal_weights_enabled")


async def capture(sub, netuid: int, head: int) -> dict | None:
    if await sub.query("SubtensorModule", "MechanismCountCurrent", [netuid]) not in (None, 0, 1):
        return None  # several mechanisms: weights and incentive are per mechanism
    epoch_block = await sub.query("SubtensorModule", "LastMechansimStepBlock", [netuid])
    if not epoch_block or head - epoch_block > 200:
        return None
    before, after = await sub.block_hash(epoch_block - 1), await sub.block_hash(epoch_block)
    mg0 = await sub.runtime_call("SubnetInfoRuntimeApi", "get_metagraph", [netuid], block_hash=before)
    mg1 = await sub.runtime_call("SubnetInfoRuntimeApi", "get_metagraph", [netuid], block_hash=after)
    if mg0["num_uids"] != mg1["num_uids"] or mg0["hotkeys"] != mg1["hotkeys"]:
        return None  # a registration in the epoch block: skip rather than guess the order
    hyper = {h["name"]: next(iter(h["value"].values()))
             for h in await sub.runtime_call("SubnetInfoRuntimeApi", "get_subnet_hyperparams_v3", [netuid], block_hash=before)}
    for item, key in (("BondsPenalty", "bonds_penalty"), ("LiquidAlphaConsensusMode", "liquid_alpha_consensus_mode"),
                      ("LastYumaStepBlock", "last_yuma_step_block")):
        hyper[key] = await sub.query("SubtensorModule", item, [netuid], block_hash=before)
    previous_consensus = await sub.query("SubtensorModule", "ConsensusByMechanism", [netuid], block_hash=before)
    weights = await sub.query_map("SubtensorModule", "Weights", [netuid], block_hash=before)
    bonds = await sub.query_map("SubtensorModule", "Bonds", [netuid], block_hash=before)
    weights_at = await sub.query_map("SubtensorModule", "Weights", [netuid], block_hash=after)
    return {
        "netuid": netuid,
        "epoch_block": epoch_block,
        "name": bytes(mg0["name"]).decode(errors="replace"),
        "owner_hotkey": mg0["owner_hotkey"],
        "tao_weight": await sub.query("SubtensorModule", "TaoWeight", [], block_hash=before),
        "stake_threshold": await sub.query("SubtensorModule", "StakeThreshold", [], block_hash=before),
        "hyper": {k: mg0.get(k, hyper.get(k)) for k in HYPER} | hyper,
        "before": {k: mg0[k] for k in BEFORE} | {"previous_consensus": list(previous_consensus or [])}
                  | {"weights": {int(i): [[int(j), int(w)] for j, w in row] for i, row in weights if row},
                     "bonds": {int(i): [[int(j), int(b)] for j, b in row] for i, row in bonds if row}},
        "after": {k: mg1[k] for k in AFTER}
                 | {"weights": {int(i): [[int(j), int(w)] for j, w in row] for i, row in weights_at if row}},
    }


async def main(network: str, netuids: list[int] | None, count: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with bt.Subtensor(network) as client:
        sub = client._substrate
        head = await client.block()
        candidates = netuids or range(1, 129)
        written = 0
        for netuid in candidates:
            try:
                snap = await capture(sub, netuid, head)
            except Exception as e:  # a pruned block or a subnet that does not exist
                print(f"netuid {netuid}: skipped ({type(e).__name__}: {str(e)[:80]})")
                continue
            if snap is None:
                continue
            path = OUT / f"{network}-sn{netuid}-{snap['epoch_block']}.json"
            path.write_text(json.dumps(snap, separators=(",", ":")) + "\n")
            print(f"wrote {path.name}: {snap['name']}, {len(snap['before']['hotkeys'])} uids, "
                  f"{len(snap['before']['weights'])} weight rows")
            written += 1
            if written >= count:
                break


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--network", default="finney")
    p.add_argument("--netuids", type=int, nargs="*")
    p.add_argument("--count", type=int, default=8)
    a = p.parse_args()
    asyncio.run(main(a.network, a.netuids, a.count))
