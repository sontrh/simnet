"""CADmind, netuid 42: its metagraph reader, stake dominance, weights and report commitment."""

import simnet
from cadmind_einstein.chain import ChainCommitter, ChainWeights, LiveChain, SubtensorReader, dominance


def test_the_hourly_weights_pay_the_miners(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(simnet_chain, simnet_client, validators=1, miners=3)
    validator, uids = subnet.validators[0], [subnet.uid(simnet_chain, miner) for miner in subnet.miners]
    simnet_chain.advance(100)  # past the weights rate limit
    chain = LiveChain(SubtensorReader(simnet_client, subnet.netuid))
    assert dominance(chain.state, validator.hotkey_ss58)["dominant"]

    weights = ChainWeights(simnet_client, validator, chain, me=validator.hotkey_ss58)
    weights.submit(list(zip(uids, (50, 30, 20))), hour=1)
    assert weights.pump() == "set"

    simnet_chain.advance_epoch(subnet.netuid)
    metagraph = simnet_client.subnets.metagraph(subnet.netuid)
    assert [round(float(metagraph.neuron(uid).incentive), 3) for uid in uids] == [0.5, 0.3, 0.2]


def test_the_report_hash_is_committed(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(simnet_chain, simnet_client)
    validator, committed = subnet.validators[0], []
    committer = ChainCommitter(simnet_client, validator, subnet.netuid,
                               on_committed=lambda sha256, block: committed.append((sha256, block)))
    committer.submit("ab" * 32, hour=1)
    assert committer.pump() == "committed"
    found = simnet_client.read("commitment", netuid=subnet.netuid, hotkey_ss58=validator.hotkey_ss58)
    assert found.fields == [{"Sha256": "0x" + "ab" * 32}]
    assert committed == [("ab" * 32, found.block)]
