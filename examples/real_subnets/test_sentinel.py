"""Sentinel, netuid 78: axons, discovery, permits and its manifest, through the SDK's async client."""

import asyncio

import bittensor as bt
import simnet
from sentinel.chain import discover_miners, has_validator_permit, publish_axon, read_manifest
from sentinel.registry import manifest_line


def test_a_published_miner_is_discovered(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(simnet_chain, simnet_client, validators=1, miners=2)
    validator, served = subnet.validators[0], subnet.miners[0]

    async def go():
        async with bt.Subtensor(network=simnet.NETWORK, substrate=simnet_chain) as subtensor:
            assert (await publish_axon(subtensor, served, subnet.netuid, "8.8.4.4", 9000)).success
            again = await publish_axon(subtensor, served, subnet.netuid, "8.8.4.5", 9000)
            assert again.error.name == "ServingRateLimitExceeded"
            assert await has_validator_permit(subtensor, subnet.netuid, validator.hotkey_ss58)
            return await discover_miners(subtensor, subnet.netuid)

    found = asyncio.run(go())
    assert [(miner.hotkey_ss58, miner.base_url) for miner in found] == [(served.hotkey_ss58, "http://8.8.4.4:9000")]


def test_a_published_manifest_is_read_back(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(simnet_chain, simnet_client)
    lines = manifest_line("cd" * 32, 1234, "https://example.org/m.json")
    call = bt.calls.Commitments.set_commitment(
        subnet.netuid, {"fields": [{f"Raw{len(line)}": line.encode()} for line in lines]})
    assert simnet_client.submit_call(call, subnet.owner, signer="hotkey").success

    async def go():
        async with bt.Subtensor(network=simnet.NETWORK, substrate=simnet_chain) as subtensor:
            return await read_manifest(subtensor, subnet.netuid, subnet.owner.hotkey_ss58)

    assert asyncio.run(go()) == (1234, "cd" * 32, "https://example.org/m.json")
