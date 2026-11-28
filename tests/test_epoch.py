"""The epoch engine on hand-built states, where the right answer can be worked out on paper."""

import pytest

from simnet import epoch
from simnet.state import RAO, Neuron, State, Subnet


def make(stakes: list[float], weights: dict[int, dict[int, float]], *, null: bool = False) -> tuple[State, Subnet]:
    """Neurons 0..n-1 registered at block 1; `stakes` in TAO; weights as fractions per validator row."""
    state = State(block=1000)
    subnet = Subnet(netuid=1, owner_hotkey="owner-hot", owner_coldkey="owner-cold", registered_at=1)
    subnet.started = True
    subnet.hyper["epoch_consensus"] = 1 if null else 0
    for uid, stake in enumerate(stakes):
        hot, cold = f"hot{uid}", f"cold{uid}"
        # permits as a previous epoch would have left them: on every staked neuron
        subnet.neurons.append(Neuron(uid, hot, cold, registered_at=1, last_update=999, validator_permit=bool(stake)))
        state.hotkey_owner[hot] = cold
        if stake:
            state.stake[(hot, cold, 1)] = int(stake * RAO)
    subnet.weights = {i: {j: int(w * 65535) for j, w in row.items()} for i, row in weights.items()}
    state.subnets[1] = subnet
    return state, subnet


def test_weighted_median():
    # 60% of stake says 0.2, 40% says 0.8: the stake-weighted median at kappa 0.5 is 0.2
    assert epoch.weighted_median([0.2, 0.8], [0.6, 0.4], 0.5) == 0.2
    assert epoch.weighted_median([0.2, 0.8], [0.4, 0.6], 0.5) == 0.8
    assert epoch.weighted_median([0.0, 0.0], [0.5, 0.5], 0.5) == 0.0


def test_agreeing_validators_split_incentive_by_weight():
    state, subnet = make([100, 100, 0, 0], {0: {2: 0.75, 3: 0.25}, 1: {2: 0.75, 3: 0.25}})
    out = epoch.run(state, subnet)
    assert out["incentive"][2] == pytest.approx(0.75, abs=1e-4)
    assert out["incentive"][3] == pytest.approx(0.25, abs=1e-4)
    assert out["dividends"][0] == pytest.approx(out["dividends"][1])


def test_a_minority_validator_is_clipped():
    # Validators 0 and 1 (70% of stake) favour miner 3; validator 2 (30%) puts everything on miner 4.
    state, subnet = make([35, 35, 30, 0, 0], {0: {3: 1.0}, 1: {3: 1.0}, 2: {4: 1.0}})
    out = epoch.run(state, subnet)
    assert out["consensus"][4] == 0.0          # the majority gives miner 4 nothing
    assert out["incentive"][4] == 0.0          # so the minority's weight on it is clipped away
    assert out["incentive"][3] == pytest.approx(1.0)
    assert out["trust"][2] == pytest.approx(0.0)
    assert out["dividends"][2] == pytest.approx(0.0)


def test_inactive_validator_loses_its_say():
    state, subnet = make([50, 50, 0, 0], {0: {2: 1.0}, 1: {3: 1.0}})
    subnet.neurons[1].last_update = 1000 - int(subnet.hyper["activity_cutoff"]) - 1
    out = epoch.run(state, subnet)
    assert out["incentive"][2] == pytest.approx(1.0)
    assert out["incentive"][3] == pytest.approx(0.0)


def test_weights_set_before_a_miner_registered_do_not_count():
    state, subnet = make([100, 0, 0], {0: {1: 0.5, 2: 0.5}})
    subnet.neurons[2].registered_at = 999  # replaced after the validator's last update
    subnet.neurons[0].last_update = 998
    out = epoch.run(state, subnet)
    assert out["incentive"][2] == 0.0
    assert out["incentive"][1] == pytest.approx(1.0)


def test_emission_splits_owner_miners_validators():
    state, subnet = make([100, 0], {0: {1: 1.0}})
    tempo = int(subnet.hyper["tempo"])
    out = epoch.run(state, subnet)
    total = RAO * tempo
    assert out["owner"] == int(total * epoch.OWNER_CUT)
    assert sum(out["emission"]) == pytest.approx(total - out["owner"], abs=2)
    assert out["emission"][1] == pytest.approx((total - out["owner"]) / 2, abs=2)


def test_null_consensus_has_one_permit_holder():
    state, subnet = make([100, 60, 0, 0], {0: {2: 0.25, 3: 0.75}, 1: {2: 1.0}}, null=True)
    out = epoch.run(state, subnet)
    assert out["permits"] == [0]
    assert out["incentive"][3] == pytest.approx(0.75, abs=1e-4)
    assert out["dividends"] == pytest.approx([0.625, 0.375, 0.0, 0.0])  # every staker, by stake
    assert out["consensus"] == [0.0] * 4


def test_null_without_weights_pays_every_uid_equally():
    state, subnet = make([100, 0, 0, 0], {}, null=True)
    out = epoch.run(state, subnet)
    assert out["incentive"] == pytest.approx([0.25] * 4)


def test_the_owner_may_weight_itself_and_always_holds_a_permit():
    state, subnet = make([10, 100, 0], {0: {0: 1.0}, 1: {0: 1.0}})
    subnet.owner_hotkey = "hot0"
    subnet.neurons[0].validator_permit = False
    out = epoch.run(state, subnet)
    assert out["incentive"][0] == pytest.approx(1.0)  # the burn pattern: all weight on the owner's UID
    assert 0 in out["permits"]


def test_stake_below_the_threshold_has_no_say():
    state, subnet = make([100, 2000, 0, 0], {0: {2: 1.0}, 1: {3: 1.0}})
    state.stake_threshold = 1000 * RAO
    subnet.owner_hotkey = "nobody"
    out = epoch.run(state, subnet)
    assert out["incentive"][3] == pytest.approx(1.0)
    assert out["permits"] == [1]


def test_bonds_build_up_across_epochs():
    state, subnet = make([60, 40, 0], {0: {2: 1.0}, 1: {2: 1.0}})
    epoch.run(state, subnet)
    first = dict(subnet.bonds)
    epoch.run(state, subnet)
    assert set(first) == {0, 1}
    assert subnet.bonds[0][2] >= first[0][2] * 0.99
