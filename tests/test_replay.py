"""simnet's epoch against real mainnet epochs (tests/fixtures/epochs, captured by tools/capture_epochs.py)."""

import pathlib

import pytest

from simnet.replay import replay

CAPTURES = sorted((pathlib.Path(__file__).parent / "fixtures" / "epochs").glob("*.json"))
U16_STEP = 1 / 65535  # the chain stores consensus, incentive and dividends as u16 fractions


@pytest.mark.parametrize("path", CAPTURES, ids=lambda p: p.stem)
def test_epoch_matches_the_chain(path):
    r = replay(str(path))
    for quantity in ("consensus", "incentive", "dividends"):
        assert r.error[quantity] <= 2 * U16_STEP, quantity
