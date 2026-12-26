import simnet
from chain.weights import submit_weights_on_chain  # RADiant's file


def test_weights_reach_the_miners(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(
        simnet_chain, simnet_client, validators=1, miners=3,
        hyper={"commit_reveal_weights_enabled": True})
    uids = [subnet.uid(simnet_chain, m) for m in subnet.miners]

    ok, _ = submit_weights_on_chain(
        network="simnet", netuid=subnet.netuid,
        wallet_name="", wallet_hotkey="",
        weights=dict(zip(uids, (0.5, 0.3, 0.2))),
        subtensor=simnet_client, wallet=subnet.validators[0])
    assert ok

    simnet_chain.advance_epoch(subnet.netuid)  # still sealed
    simnet_chain.advance_epoch(subnet.netuid)  # opened, and counted
    mg = simnet_client.subnets.metagraph(subnet.netuid)
    paid = [round(float(mg.neuron(u).incentive), 3) for u in uids]
    assert paid == [0.5, 0.3, 0.2]
