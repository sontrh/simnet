"""pytest fixtures, available once simnet is installed:

    def test_my_validator(simnet_chain, simnet_client):
        subnet = simnet.build_subnet(simnet_chain, simnet_client, validators=1, miners=3)
        ...

`simnet_chain` is a fresh `simnet.Chain` per test; `simnet_client` is a `bt.Subtensor` connected to it.
"""

from __future__ import annotations

import warnings

import bittensor as bt
import pytest

from .chain import NETWORK, Chain


@pytest.fixture
def simnet_chain() -> Chain:
    return Chain()


@pytest.fixture
def simnet_client(simnet_chain: Chain):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        client = bt.Subtensor(network=NETWORK, substrate=simnet_chain)
        yield client
        client.close()
