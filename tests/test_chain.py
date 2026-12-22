"""simnet as the SDK sees it: unmodified bittensor 11 calls against the simulated chain."""

import bittensor as bt
import pytest

import simnet
from simnet import build_subnet


def outcome(client, intent, wallet) -> str:
    """'ok', or the chain error name the SDK reports (from its preflight or from the chain)."""
    try:
        result = client.execute(intent, wallet)
    except bt.BittensorError as e:  # refused by the SDK itself, before signing
        return f"preflight: {e}"
    if result.success:
        return "ok"
    return result.error.name if result.error is not None else result.message


def test_block_and_clock(simnet_chain, simnet_client):
    assert simnet_client.block == 1
    simnet_chain.advance(9)
    assert simnet_client.block == 10


def test_lifecycle_incentive_follows_weights(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=3)
    simnet_chain.advance(100)
    v = s.validators[0]
    uids = [s.uid(simnet_chain, m) for m in s.miners]
    assert outcome(simnet_client, bt.SetWeights(netuid=s.netuid, uids=uids, weights=[0.5, 0.3, 0.2]), v) == "ok"
    simnet_chain.advance_epoch(s.netuid)

    mg = simnet_client.subnets.metagraph(s.netuid)
    incentive = [round(float(mg.neuron(u).incentive), 3) for u in uids]
    assert incentive == [0.5, 0.3, 0.2]
    assert float(mg.neuron(s.uid(simnet_chain, v)).dividends) == pytest.approx(1.0, abs=1e-4)


def test_registration_respects_the_price_limit(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=1)
    late = simnet_chain.account("Late", tao=100)
    price = simnet_chain.state.subnets[s.netuid].extra["burn"]
    below, enough = (bt.calls.SubtensorModule.register_limit(netuid=s.netuid, hotkey=late.hotkey_ss58, limit_price=limit)
                     for limit in (price - 1, price))
    refused = simnet_client.submit_call(below, late)
    assert not refused.success and refused.error.name == "RegistrationPriceLimitExceeded"
    assert simnet_client.submit_call(enough, late).success
    assert s.uid(simnet_chain, late) == 3


def test_weights_are_stored_max_upscaled(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=2)
    simnet_chain.advance(100)
    uids = [s.uid(simnet_chain, m) for m in s.miners]
    simnet_client.execute(bt.SetWeights(netuid=s.netuid, uids=uids, weights=[0.7, 0.3]), s.validators[0])
    row = simnet_chain.state.subnets[s.netuid].weights[s.uid(simnet_chain, s.validators[0])]
    assert max(row.values()) == 65535
    assert row[uids[1]] == pytest.approx(65535 * 3 / 7, abs=2)


def test_registration_and_staking_reach_the_metagraph(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=[100, 50], miners=2)
    mg = simnet_client.subnets.metagraph(s.netuid)
    assert len(mg) == 5  # owner, two validators, two miners
    assert mg.neuron(0).hotkey == s.owner.hotkey_ss58
    stakes = {n.hotkey: n.total_stake.alpha for n in mg}
    assert stakes[s.validators[0].hotkey_ss58] >= 100
    assert stakes[s.validators[1].hotkey_ss58] >= 50


@pytest.mark.parametrize("case", [
    "register twice", "start call by a stranger", "start call twice", "stake more than balance",
    "weights without permit", "weights too fast", "old version key", "serve twice", "duplicate uids",
])
def test_refusals_carry_the_chain_error(simnet_chain, simnet_client, case):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=2,
                     hyper={"weights_version": 7})
    c, n, v, m = simnet_client, s.netuid, s.validators[0], s.miners[0]
    miners = [s.uid(simnet_chain, x) for x in s.miners]
    simnet_chain.advance(100)

    if case == "register twice":
        got = outcome(c, bt.BurnedRegister(netuid=n, hotkey_ss58=m.hotkey_ss58), m)
        expected = "HotKeyAlreadyRegisteredInSubNet"
    elif case == "start call by a stranger":
        got = outcome(c, bt.StartCall(netuid=n), m)
        expected = "BadOrigin"
    elif case == "start call twice":
        got = outcome(c, bt.StartCall(netuid=n), s.owner)
        expected = "FirstEmissionBlockNumberAlreadySet"
    elif case == "stake more than balance":
        got = outcome(c, bt.AddStake(hotkey_ss58=v.hotkey_ss58, netuid=n, amount_tao=10_000), v)
        expected = "NotEnoughBalanceToStake"
    elif case == "weights without permit":
        simnet_chain.state.subnets[n].neurons[miners[0]].validator_permit = False
        got = outcome(c, bt.SetWeights(netuid=n, uids=[miners[1]], weights=[1.0], version_key=7), m)
        expected = "NeuronNoValidatorPermit"
    elif case == "weights too fast":
        assert outcome(c, bt.SetWeights(netuid=n, uids=miners, weights=[1, 1], version_key=7), v) == "ok"
        got = outcome(c, bt.SetWeights(netuid=n, uids=miners, weights=[1, 1], version_key=7), v)
        expected = "SettingWeightsTooFast"
    elif case == "old version key":
        got = outcome(c, bt.SetWeights(netuid=n, uids=miners, weights=[1, 1], version_key=3), v)
        expected = "IncorrectWeightVersionKey"
    elif case == "serve twice":
        assert outcome(c, bt.ServeAxon(netuid=n, ip="10.0.0.1", port=8091), m) == "ok"
        got = outcome(c, bt.ServeAxon(netuid=n, ip="10.0.0.1", port=8092), m)
        expected = "ServingRateLimitExceeded"
    elif case == "duplicate uids":
        # the SDK refuses these while building the intent; the chain refuses them too
        with pytest.raises(bt.BittensorError, match="Duplicate"):
            bt.SetWeights(netuid=n, uids=[miners[0], miners[0]], weights=[1, 1])
        with pytest.raises(simnet.DispatchFailed) as refused:
            simnet.calls.dispatch(simnet_chain.state, v.hotkey_ss58, "SubtensorModule", "set_mechanism_weights",
                                  {"netuid": n, "mecid": 0, "dests": [miners[0], miners[0]],
                                   "weights": [1, 1], "version_key": 7})
        got, expected = refused.value.name, "DuplicateUids"
    # The SDK refuses some of these itself before signing, from the same state; either way the
    # developer sees the problem. Accept the chain's name or the SDK's preflight message.
    assert got == expected or (got.startswith("preflight:") and _matches(got, expected)), got


PREFLIGHT_WORDS = {
    "SettingWeightsTooFast": "rate limit",
    "HotKeyAlreadyRegisteredInSubNet": "already registered",
    "NotEnoughBalanceToStake": "balance",
    "DuplicateUids": "duplicate",
    "IncorrectWeightVersionKey": "version",
}


def _matches(message: str, expected: str) -> bool:
    word = PREFLIGHT_WORDS.get(expected)
    return word is not None and word in message.lower()


def test_unsupported_calls_say_what_is_missing(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=1)
    with pytest.raises(simnet.NotSimulated) as e:
        simnet_client.execute(bt.MoveStake(origin_hotkey_ss58=s.validators[0].hotkey_ss58,
                                           dest_hotkey_ss58=s.owner.hotkey_ss58,
                                           origin_netuid=s.netuid, dest_netuid=s.netuid,
                                           amount_alpha=1), s.validators[0])
    assert "MoveStake" in str(e.value) or "move_stake" in str(e.value) or "simnet does not simulate" in str(e.value)


def test_snapshot_branches_state(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=1)
    saved = simnet_chain.state.snapshot()
    simnet_chain.advance(500)
    assert simnet_chain.state.block != saved.block
    simnet_chain.state = saved
    assert simnet_client.block == saved.block


def test_owner_hyperparameter_and_root_setters(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=1)
    subnet = simnet_chain.state.subnets[s.netuid]
    alice, outsider = simnet_chain.account("Alice"), simnet_chain.account("Outsider", tao=10)
    A = bt.calls.AdminUtils

    def raw(call, wallet):
        result = simnet_client.submit_call(call, wallet)
        return "ok" if result.success else result.error.name

    def sudo(call, wallet=alice):
        return raw(bt.calls.Sudo.sudo(call=simnet_client.compose(call)), wallet)

    assert outcome(simnet_client, bt.SetHyperparameter(netuid=s.netuid, name="immunity_period", value=77), s.owner) == "ok"
    assert subnet.hyper["immunity_period"] == 77
    assert outcome(simnet_client, bt.SetHyperparameter(netuid=s.netuid, name="immunity_period", value=1), outsider) == "BadOrigin"
    # tempo: the owner within [MinTempo, MaxTempo], root anything; rate limits are root only
    assert raw(A.sudo_set_tempo(netuid=s.netuid, tempo=20), s.owner) == "TempoOutOfBounds"
    assert raw(A.sudo_set_weights_set_rate_limit(netuid=s.netuid, weights_set_rate_limit=0), s.owner) == "BadOrigin"
    assert sudo(A.sudo_set_tempo(netuid=s.netuid, tempo=20), outsider) == "BadSigner"
    assert sudo(A.sudo_set_tempo(netuid=s.netuid, tempo=20)) == "ok"
    assert sudo(A.sudo_set_weights_set_rate_limit(netuid=s.netuid, weights_set_rate_limit=0)) == "ok"
    assert (subnet.hyper["tempo"], subnet.hyper["weights_rate_limit"]) == (20, 0)
    assert sudo(A.sudo_set_start_call_delay(delay=5)) == "ok" and simnet_chain.state.start_call_delay == 5
    assert simnet_client.query(bt.storage.Sudo.Key) == alice.ss58


def test_new_subnets_start_on_yuma3(simnet_chain, simnet_client):
    s = build_subnet(simnet_chain, simnet_client, validators=1, miners=1)
    assert simnet_chain.state.subnets[s.netuid].hyper["yuma_version"] == 3
