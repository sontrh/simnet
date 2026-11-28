"""Contract: what simnet renders has the keys and value types the live chain returns.

The reference is tests/fixtures/finney-runtime-shapes.json, captured from mainnet with
tools/capture_fixtures.py. When the runtime changes a result's shape, recapture and these tests say
which keys moved.
"""

import asyncio
import json
import pathlib

import pytest

from simnet import build_subnet

FIXTURE = json.loads((pathlib.Path(__file__).parent / "fixtures" / "finney-runtime-shapes.json").read_text())


def shape(value):
    """A value's type skeleton: dicts by key, lists by their first element, scalars by type."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if value is None:
        return "none"
    return type(value).__name__


def differences(ours, theirs, path="") -> list[str]:
    out = []
    if isinstance(theirs, dict) and isinstance(ours, dict):
        for key in sorted(set(theirs) - set(ours)):
            out.append(f"{path}.{key}: missing")
        for key in sorted(set(ours) - set(theirs)):
            out.append(f"{path}.{key}: not on chain")
        for key in sorted(set(ours) & set(theirs)):
            out += differences(ours[key], theirs[key], f"{path}.{key}")
    elif isinstance(theirs, list) and isinstance(ours, list):
        if theirs and ours:  # an empty list on either side carries no element type
            out += differences(ours[0], theirs[0], f"{path}[0]")
    elif "none" in (ours, theirs):
        pass  # optional fields (e.g. identity) may be null on either side
    elif ours != theirs:
        out.append(f"{path}: {ours} here, {theirs} on chain")
    return out


@pytest.fixture
def rendered(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=2)
    call = lambda api, method: asyncio.run(simnet_chain.runtime_call(api, method, [s.netuid]))
    return {
        "SubnetInfoRuntimeApi.get_metagraph": call("SubnetInfoRuntimeApi", "get_metagraph"),
        "SubnetInfoRuntimeApi.get_subnet_hyperparams_v3": call("SubnetInfoRuntimeApi", "get_subnet_hyperparams_v3"),
        "NeuronInfoRuntimeApi.get_neurons_lite": call("NeuronInfoRuntimeApi", "get_neurons_lite"),
    }


@pytest.mark.parametrize("name", sorted(FIXTURE["calls"]))
def test_runtime_result_shape_matches_mainnet(rendered, name):
    diff = differences(shape(rendered[name]), shape(FIXTURE["calls"][name]), name)
    assert not diff, "\n".join(diff)


def test_every_mainnet_hyperparameter_is_rendered(rendered):
    ours = {h["name"]: next(iter(h["value"])) for h in rendered["SubnetInfoRuntimeApi.get_subnet_hyperparams_v3"]}
    theirs = {h["name"]: next(iter(h["value"])) for h in FIXTURE["calls"]["SubnetInfoRuntimeApi.get_subnet_hyperparams_v3"]}
    assert ours == theirs
