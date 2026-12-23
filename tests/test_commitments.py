"""The Commitments pallet: what a hotkey publishes, the limits, and timelocked fields that open by themselves."""

import hashlib

import bittensor as bt
import bittensor_core
import pytest

import simnet

commit = bt.calls.Commitments.set_commitment


@pytest.fixture
def subnet(simnet_chain, simnet_client):
    return simnet.build_subnet(simnet_chain, simnet_client, validators=1, miners=2)


def publish(client, subnet, who, *fields, netuid=None):
    return client.submit_call(commit(netuid or subnet.netuid, {"fields": list(fields)}), who, signer="hotkey")


def read(client, subnet, who):
    return client.read("commitment", netuid=subnet.netuid, hotkey_ss58=who.hotkey_ss58)


def test_a_commitment_is_read_back_and_replaced(simnet_chain, simnet_client, subnet):
    miner = subnet.miners[0]
    assert read(simnet_client, subnet, miner) is None
    assert publish(simnet_client, subnet, miner, {"Raw5": b"hello"}, {"Raw6": " world"}).success
    found = read(simnet_client, subnet, miner)
    assert (found.data, found.block) == ("hello world", simnet_chain.state.block)
    assert found.fields == [{"Raw5": "0x" + b"hello".hex()}, {"Raw6": "0x" + b" world".hex()}]  # as mainnet renders them

    digest = hashlib.sha256(b"a report").hexdigest()
    assert publish(simnet_client, subnet, miner, {"Sha256": "0x" + digest}).success
    neuron = simnet_client.subnets.metagraph(subnet.netuid).neuron(subnet.uid(simnet_chain, miner))
    assert neuron.commitment.data == f"sha256:0x{digest}"
    assert list(simnet_client.subnets.commitments(subnet.netuid)) == [miner.hotkey_ss58]


def test_refusals_carry_the_chains_names(simnet_chain, simnet_client, subnet):
    miner, stranger = subnet.miners[0], simnet_chain.account("Stranger", tao=1)
    assert publish(simnet_client, subnet, stranger, {"Raw1": b"x"}).error.name == "HotKeyNotRegisteredInSubNet"
    assert publish(simnet_client, subnet, miner, {"Raw1": b"x"}, netuid=99).error.name == "SubnetNotExists"
    failed = {"TimelockRevealFailed": {"encrypted": b"x", "reveal_round": 1}}  # only the chain writes this one
    assert publish(simnet_client, subnet, miner, failed).error.name == "BadRequest"


def test_the_space_limit_is_per_epoch(simnet_chain, simnet_client, subnet):
    miner, other = subnet.miners
    big = {"BigRaw": b"x" * 512}
    assert publish(simnet_client, subnet, miner, big, big, big).success
    assert publish(simnet_client, subnet, miner, big, big, big).success  # 3,072 of 3,100 bytes
    result = publish(simnet_client, subnet, miner, {"Raw1": b"x"})  # counts for 100
    assert result.error.name == "RateLimitExceeded" and "SpaceLimitExceeded" in result.message
    assert publish(simnet_client, subnet, other, {"Raw1": b"x"}).success
    simnet_chain.advance_epoch(subnet.netuid)
    assert publish(simnet_client, subnet, miner, {"Raw1": b"x"}).success


def test_a_timelocked_field_opens_by_itself(simnet_chain, simnet_client, subnet):
    miner = subnet.miners[0]
    sealed = bt.timelock.encrypt("the model is out", "10m")
    lock = {"TimelockEncrypted": {"encrypted": sealed.encrypted, "reveal_round": sealed.reveal_round}}
    assert publish(simnet_client, subnet, miner, {"Raw4": b"soon"}, lock).success
    neuron = simnet_client.subnets.commitments(subnet.netuid)[miner.hotkey_ss58]
    assert neuron.encrypted and neuron.reveal_round == sealed.reveal_round and neuron.revealed == []

    simnet_chain.advance(45)  # nine minutes
    assert simnet_client.read("revealed_commitment", netuid=subnet.netuid, hotkey_ss58=miner.hotkey_ss58) is None
    simnet_chain.advance(6)
    rows = simnet_client.read("revealed_commitment", netuid=subnet.netuid, hotkey_ss58=miner.hotkey_ss58)
    assert [text for text, _ in rows] == ["the model is out"]
    after = simnet_client.subnets.commitments(subnet.netuid)[miner.hotkey_ss58]
    assert [block for block, _ in after.revealed] == [rows[0][1]]
    assert after.data == "soon" and not after.encrypted  # the plain field stays


def test_the_last_ten_reveals_are_kept(simnet_chain, simnet_client, subnet):
    miner = subnet.miners[0]
    for i in range(12):
        ciphertext, reveal_round = bittensor_core.get_encrypted_commitment(f"note {i}", 2, 12.0)
        assert publish(simnet_client, subnet, miner, {"TimelockEncrypted": {"encrypted": ciphertext, "reveal_round": reveal_round}}).success
        simnet_chain.advance(3)
        assert read(simnet_client, subnet, miner) is None  # nothing left to keep
    rows = simnet_client.read("revealed_commitment", netuid=subnet.netuid, hotkey_ss58=miner.hotkey_ss58)
    assert [text for text, _ in rows] == [f"{chr(len(f'note {i}') << 2)}note {i}" for i in range(2, 12)]  # a SCALE string


def test_only_what_the_sdk_sealed_here_can_be_opened(simnet_client, subnet):
    foreign = {"TimelockEncrypted": {"encrypted": b"sealed elsewhere", "reveal_round": 99_999_999}}
    with pytest.raises(simnet.NotSimulated, match="did not encrypt"):
        publish(simnet_client, subnet, subnet.miners[0], foreign)


@pytest.mark.parametrize("fields", [[{"Raw4": b"hello"}], [{"BigRaw": b"x" * 513}], [{"Sha256": b"x"}], [{"Raw1": b"x"}] * 4])
def test_what_the_types_cannot_hold_is_a_plain_error(simnet_client, subnet, fields):
    with pytest.raises(ValueError):
        publish(simnet_client, subnet, subnet.miners[0], *fields)


def test_a_pruned_neuron_leaves_nothing_behind(simnet_chain, simnet_client, subnet):
    miner = subnet.miners[0]
    publish(simnet_client, subnet, miner, {"Raw1": b"x"})
    state = simnet_chain.state.subnets[subnet.netuid]
    state.extra["max_uids"], state.hyper["immunity_period"] = len(state.neurons), 0
    for neuron in state.neurons:
        neuron.pruning_score = 0 if neuron.hotkey == miner.hotkey_ss58 else 100
    new = simnet_chain.account("Newcomer", tao=10)
    assert simnet_client.execute(bt.BurnedRegister(netuid=subnet.netuid, hotkey_ss58=new.hotkey_ss58), new).success
    assert state.uid_of(miner.hotkey_ss58) is None
    assert simnet_client.subnets.commitments(subnet.netuid) == {}


@pytest.mark.parametrize("allowed", [False, True])
def test_the_reset_flag_clears_the_miners_bonds_where_the_owner_allows_it(simnet_chain, simnet_client, subnet, allowed):
    validator, uids = subnet.validators[0], [subnet.uid(simnet_chain, m) for m in subnet.miners]
    simnet_chain.advance(100)
    simnet_client.execute(bt.SetWeights(netuid=subnet.netuid, uids=uids, weights=[1, 1]), validator)
    simnet_chain.advance_epoch(subnet.netuid)
    state = simnet_chain.state.subnets[subnet.netuid]
    state.hyper["bonds_reset_enabled"] = allowed
    assert publish(simnet_client, subnet, subnet.miners[0], "ResetBondsFlag").success
    assert set(state.bonds[subnet.uid(simnet_chain, validator)]) == (set(uids[1:]) if allowed else set(uids))
    assert read(simnet_client, subnet, subnet.miners[0]).fields == ["ResetBondsFlag"]
