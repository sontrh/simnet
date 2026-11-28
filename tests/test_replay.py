"""simnet's epoch against real mainnet epochs (tests/fixtures/epochs, captured by tools/capture_epochs.py)."""

import pathlib

import pytest

from simnet.replay import replay

CAPTURES = sorted((pathlib.Path(__file__).parent / "fixtures" / "epochs").glob("*.json"))


@pytest.mark.parametrize("path", CAPTURES, ids=lambda p: p.stem)
def test_epoch_matches_the_chain(path):
    r = replay(str(path))
    assert r.error["consensus"] <= 2e-3
    assert r.error["incentive"] <= 2e-3
    if not any("bonds not modelled" in n for n in r.notes):
        assert r.error["dividends"] <= 5e-3
