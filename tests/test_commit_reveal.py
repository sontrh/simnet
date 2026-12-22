"""Commit-reveal: weights stay sealed until their epoch, through the SDK's own encryption."""

import bittensor as bt
import pytest

import simnet
from simnet import build_subnet
from simnet.calls import weights_hash

CALLS = bt.calls.SubtensorModule


def subnet(chain, client, period=1, miners=3):
    s = build_subnet(chain, client, validators=1, miners=miners,
                     hyper={"commit_reveal_weights_enabled": True, "commit_reveal_period": period})
    chain.advance(50)
    return s, s.validators[0], [s.uid(chain, m) for m in s.miners]


def error(result):
    return None if result.success else result.error.name


@pytest.mark.parametrize("period", [1, 2, 3])
def test_weights_open_just_after_their_reveal_epoch_starts(simnet_chain, simnet_client, period):
    s, v, uids = subnet(simnet_chain, simnet_client, period)
    result = simnet_client.execute(bt.SetWeights(netuid=s.netuid, uids=uids, weights=[0.5, 0.3, 0.2]), v)
    assert result.success and result.data["reveal_round"] > 0
    pending = simnet_client.weights.timelocked_weight_commits(s.netuid)
    assert [c["hotkey"] for rows in pending.values() for c in rows] == [v.hotkey_ss58]

    state = simnet_chain.state.subnets[s.netuid]
    for _ in range(period):
        assert state.weights == {}  # nobody can read them yet
        simnet_chain.advance_epoch(s.netuid)
    # The SDK aims the drand round three blocks past the epoch block, as mainnet shows
    simnet_chain.advance(2)
    assert state.weights == {}
    simnet_chain.advance(1)
    assert set(state.weights[s.uid(simnet_chain, v)]) == set(uids)
    assert simnet_chain.reveals[0]["block"] == state.last_epoch + 3
    # so that epoch was computed without them: they count in the next one
    assert [float(simnet_client.subnets.metagraph(s.netuid).neuron(u).incentive) for u in uids] == [0, 0, 0]
    simnet_chain.advance_epoch(s.netuid)
    metagraph = simnet_client.subnets.metagraph(s.netuid)
    assert [round(float(metagraph.neuron(u).incentive), 3) for u in uids] == [0.5, 0.3, 0.2]
    assert simnet_client.weights.timelocked_weight_commits(s.netuid) == {}
    assert [r["error"] for r in simnet_chain.reveals] == [None]


def test_plain_weights_are_refused(simnet_chain, simnet_client):
    s, v, uids = subnet(simnet_chain, simnet_client)
    call = CALLS.set_weights(netuid=s.netuid, dests=uids, weights=[1, 1, 1], version_key=0)
    assert error(simnet_client.submit_call(call, v, signer="hotkey")) == "BadRequest"  # as the chain names it


def test_bad_request_says_why(simnet_chain, simnet_client):
    s, v, uids = subnet(simnet_chain, simnet_client)
    call = CALLS.set_weights(netuid=s.netuid, dests=uids, weights=[1, 1, 1], version_key=0)
    assert "CommitRevealEnabled" in simnet_client.submit_call(call, v, signer="hotkey").message


def test_a_commit_dropped_at_its_reveal_says_why(simnet_chain, simnet_client):
    s, v, uids = subnet(simnet_chain, simnet_client, period=2)
    assert simnet_client.execute(bt.SetWeights(netuid=s.netuid, uids=uids, weights=[1, 1, 1]), v).success
    simnet_chain.state.subnets[s.netuid].hyper["weights_version"] = 9  # the owner moves on before the reveal
    simnet_chain.advance_epoch(s.netuid)
    simnet_chain.advance_epoch(s.netuid)
    simnet_chain.advance(3)
    assert simnet_chain.state.subnets[s.netuid].weights == {}
    assert [r["error"] for r in simnet_chain.reveals] == ["IncorrectWeightVersionKey"]


def test_a_commit_whose_round_is_out_too_late_expires(simnet_chain, simnet_client):
    s, v, uids = subnet(simnet_chain, simnet_client)
    assert simnet_client.execute(bt.SetWeights(netuid=s.netuid, uids=uids, weights=[1, 1, 1]), v).success
    simnet_chain.advance_epoch(s.netuid)
    simnet_chain.state.subnets[s.netuid].hyper["tempo"] = 2  # the reveal epoch is over before the round is out
    simnet_chain.advance(2)
    assert simnet_chain.state.subnets[s.netuid].weights == {}
    assert [r["error"] for r in simnet_chain.reveals] == ["ExpiredWeightCommit"]


def test_a_commit_does_not_count_on_a_miner_that_registered_after_it(simnet_chain, simnet_client):
    s, v, uids = subnet(simnet_chain, simnet_client, period=2)
    n = s.netuid
    late_uid = max(uids) + 1
    assert simnet_client.execute(bt.SetWeights(netuid=n, uids=uids, weights=[1, 1, 1]), v).success
    late = simnet_chain.account("Late", tao=10)
    assert simnet_client.execute(bt.BurnedRegister(netuid=n, hotkey_ss58=late.hotkey_ss58), late).success
    # weights on the newcomer, stored while the older commit is still sealed
    simnet_chain.state.subnets[n].weights[s.uid(simnet_chain, v)] = {uids[0]: 65535, late_uid: 65535}
    simnet_chain.state.subnets[n].neurons[s.uid(simnet_chain, v)].last_update = simnet_chain.state.block + 1
    simnet_chain.advance_epoch(n)
    metagraph = simnet_client.subnets.metagraph(n)
    assert float(metagraph.neuron(uids[0]).incentive) == pytest.approx(1.0, abs=1e-4)
    assert float(metagraph.neuron(late_uid).incentive) == 0


def test_manual_commit_and_reveal(simnet_chain, simnet_client):
    s, v, uids = subnet(simnet_chain, simnet_client)
    n, values, salt = s.netuid, [65535, 32768, 1], [7, 8, 9]
    sealed = "0x" + weights_hash(v.hotkey_ss58, n, uids, values, salt, 0).hex()
    commit = lambda: error(simnet_client.execute(bt.CommitWeightHash(netuid=n, commit_hash=sealed), v))
    reveal = lambda salt=salt: error(simnet_client.submit_call(
        CALLS.reveal_weights(netuid=n, uids=uids, values=values, salt=salt, version_key=0), v, signer="hotkey"))

    assert reveal() == "NoWeightsCommitFound"
    assert commit() is None
    assert commit() == "RateLimitExceeded"
    assert reveal() == "RevealTooEarly"
    assert reveal([1]) == "NoWeightsCommitFound"
    simnet_chain.advance_epoch(n)
    assert reveal() is None
    assert simnet_chain.state.subnets[n].weights[s.uid(simnet_chain, v)] == dict(zip(uids, values))
    assert commit() is None
    simnet_chain.advance_epoch(n)
    simnet_chain.advance_epoch(n)
    assert reveal() == "RevealTooEarly"  # the chain says so for a late one too


def test_commits_need_commit_reveal(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=1)
    simnet_chain.advance(50)
    call = CALLS.commit_weights(netuid=s.netuid, commit_hash="0x" + "00" * 32)
    assert error(simnet_client.submit_call(call, s.validators[0], signer="hotkey")) == "BadRequest"


def test_a_foreign_ciphertext_is_not_guessed_at(simnet_chain, simnet_client):
    s, v, _ = subnet(simnet_chain, simnet_client)
    call = CALLS.commit_timelocked_weights(netuid=s.netuid, commit=b"not ours", reveal_round=1, commit_reveal_version=4)
    with pytest.raises(simnet.NotSimulated, match="did not encrypt"):
        simnet_client.submit_call(call, v, signer="hotkey")


def test_an_epoch_runs_every_tempo_blocks(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=1)
    state = simnet_chain.state.subnets[s.netuid]
    first = state.last_epoch
    simnet_chain.advance(2 * int(state.hyper["tempo"]))
    assert state.last_epoch - first == 2 * int(state.hyper["tempo"])  # as on mainnet, not tempo + 1
