import bittensor as bt
import simnet


def set_weights(client, wallet, netuid, scores):
    """The validator's own code: send this round's scores."""
    uids, weights = list(scores), list(scores.values())
    intent = bt.SetWeights(netuid=netuid, uids=uids, weights=weights)
    try:
        client.execute(intent, wallet)
    except bt.ChainError as refused:
        print("not sent, the next round tries again:", refused)


def test_the_better_miner_earns_more(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(simnet_chain, simnet_client,
                                 validators=1, miners=2)
    validator = subnet.validators[0]
    a, b = (subnet.uid(simnet_chain, m) for m in subnet.miners)

    # it scores its miners every 20 blocks; b soon gets better
    rounds = [{a: 0.9, b: 0.1}, {a: 0.2, b: 0.8},
              {a: 0.1, b: 0.9}, {a: 0.1, b: 0.9}]
    for scores in rounds:
        set_weights(simnet_client, validator, subnet.netuid, scores)
        simnet_chain.advance(20)

    simnet_chain.advance_epoch(subnet.netuid)
    mg = simnet_client.subnets.metagraph(subnet.netuid)
    assert mg.neuron(b).incentive > mg.neuron(a).incentive
