"""RADiant, netuid 142: its weight submission, on a subnet with commit-reveal as on mainnet."""

import simnet
from chain.weights import submit_weights_on_chain


def test_weights_reach_the_miners_through_commit_reveal(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(simnet_chain, simnet_client, validators=1, miners=3,
                                 hyper={"commit_reveal_weights_enabled": True})
    uids = [subnet.uid(simnet_chain, miner) for miner in subnet.miners]
    simnet_chain.advance(100)  # past the weights rate limit

    ok, _ = submit_weights_on_chain(
        network="simnet", netuid=subnet.netuid, wallet_name="", wallet_hotkey="",
        weights=dict(zip(uids, (0.5, 0.3, 0.2))), subtensor=simnet_client, wallet=subnet.validators[0])
    assert ok

    simnet_chain.advance_epoch(subnet.netuid)  # still sealed
    simnet_chain.advance_epoch(subnet.netuid)  # opened, and counted
    metagraph = simnet_client.subnets.metagraph(subnet.netuid)
    assert [round(float(metagraph.neuron(uid).incentive), 3) for uid in uids] == [0.5, 0.3, 0.2]
