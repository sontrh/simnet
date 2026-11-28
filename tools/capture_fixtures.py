"""Capture the shape of real runtime-API results from a live network, for simnet's contract tests.

    python tools/capture_fixtures.py [network] [netuid]

Lists are cut to their first two elements: the tests compare keys and value types, not values.
Read-only; needs no key.
"""

import asyncio
import json
import pathlib
import sys

import bittensor as bt

OUT = pathlib.Path(__file__).resolve().parent.parent / "tests" / "fixtures"
CALLS = [
    ("SubnetInfoRuntimeApi", "get_metagraph"),
    ("SubnetInfoRuntimeApi", "get_subnet_hyperparams_v3"),
    ("NeuronInfoRuntimeApi", "get_neurons_lite"),
]


def cut(value):
    if isinstance(value, dict):
        return {k: cut(v) for k, v in value.items()}
    if isinstance(value, list):
        if value and all(isinstance(v, dict) and "name" in v for v in value):
            return [cut(v) for v in value]  # named records (hyperparameters): keep every name
        return [cut(v) for v in value[:2]]
    return value


async def main(network: str, netuid: int) -> None:
    async with bt.Subtensor(network) as client:
        block = await client.block()
        shapes = {"network": network, "netuid": netuid, "block": block, "calls": {}}
        for api, method in CALLS:
            raw = await client._substrate.runtime_call(api, method, [netuid])
            shapes["calls"][f"{api}.{method}"] = cut(raw)
    path = OUT / f"{network}-runtime-shapes.json"
    path.write_text(json.dumps(shapes, indent=1, default=str) + "\n")
    print(f"wrote {path} (block {block})")


if __name__ == "__main__":
    args = sys.argv[1:]
    asyncio.run(main(args[0] if args else "finney", int(args[1]) if len(args) > 1 else 1))
