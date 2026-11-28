"""Adversarial scenarios: short runs whose outcome Yuma's design predicts."""

import pathlib

import pytest

from simnet import cli
from simnet.scenarios import Group, Scenario, View, run, spearman

SCENARIOS = pathlib.Path(__file__).parent.parent / "scenarios"
QUALITY = [0.9, 0.7, 0.5, 0.3]


def honest(count=3):
    return Group("honest", "validator", count=count)


def miners():
    return Group("miners", "miner", count=len(QUALITY), quality=QUALITY)


def short(groups, **kw):
    return run(Scenario("test", groups, epochs=kw.pop("epochs", 16), warmup=kw.pop("warmup", 6), **kw))


def test_spearman():
    assert spearman([1, 2, 3], [10, 20, 30]) == pytest.approx(1.0)
    assert spearman([1, 2, 3], [30, 20, 10]) == pytest.approx(-1.0)
    assert spearman([1, 2, 2], [1, 2, 2]) == pytest.approx(1.0)


def test_honest_subnet_pays_by_quality():
    r = short([honest(), miners()])
    assert r.spearman == pytest.approx(1.0)
    assert r.metric("honest.ratio") == pytest.approx(1.0, abs=0.01)


def test_a_colluding_minority_is_clipped():
    r = short([honest(4), Group("cartel", "validator", count=2, policy="colluder", target="friend"),
               miners(), Group("friend", "miner", quality=0.1)])
    assert r.metric("cartel.ratio") < 0.5
    assert r.metric("friend.ratio") < 1.5


def test_a_stake_majority_decides_consensus():
    r = short([honest(4), Group("whale", "validator", stake=600, policy="colluder", target="friend"),
               miners(), Group("friend", "miner", quality=0.1)])
    assert r.metric("friend.share") > 0.9
    assert r.spearman < 0


def test_a_lazy_validator_loses_dividends():
    # Its last weights count until it goes inactive (activity_cutoff), then its bonds decay.
    r = short([honest(), Group("lazy", "validator", active_epochs=2), miners()], epochs=24, warmup=12,
              hyper={"activity_cutoff": 300})
    assert r.metric("lazy.ratio") < 0.5


def test_a_custom_policy_is_called_through_the_sdk():
    seen = []

    def top_one(view: View):
        seen.append((view.epoch, view.uid, len(view.metagraph())))
        best = max(view.scores, key=view.scores.get)
        return {best: 1.0}

    # Three validators, so they keep a stake majority over the owner and the miners, whose emission is
    # staked on them and who hold permits without setting weights until they go inactive.
    r = short([Group("mine", "validator", count=3, policy=top_one), miners()], epochs=6, warmup=2)
    assert len(seen) == 18
    assert r.rows[1]["share"] == pytest.approx(1.0)  # all incentive to the miners group
    assert max(r.epochs[-1]["incentive"].values()) == pytest.approx(1.0, abs=1e-3)  # and to one miner in it


def test_unknown_policy_is_reported():
    with pytest.raises(ValueError, match="unknown policy"):
        short([Group("v", "validator", policy="psychic"), miners()], epochs=1, warmup=0)


@pytest.mark.parametrize("path", sorted(SCENARIOS.glob("*.toml")), ids=lambda p: p.stem)
def test_shipped_scenarios_load(path):
    s = Scenario.load(str(path))
    assert s.groups and s.expect and s.description


def test_cli_exit_code_and_report(tmp_path, capsys):
    report = tmp_path / "report.md"
    ok = cli.main(["run", str(SCENARIOS / "baseline.toml"), "--epochs", "8", "--report", str(report)])
    assert ok == 0
    assert "## baseline: PASS" in report.read_text()
    bad = cli.main(["run", str(SCENARIOS / "colluding-majority.toml"), "--epochs", "8"])
    assert bad == 1
    assert "FAIL  colluding-majority" in capsys.readouterr().out
