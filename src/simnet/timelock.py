"""Opening the SDK's timelocked weight commits without the drand network.

With commit-reveal on, `SetWeights` encrypts the weights to a future round of the drand beacon, and
the chain decrypts them once that round's signature is published. An offline chain never gets the
signature. So simnet watches the SDK's own encryption call: the SDK still encrypts for real and submits
the real ciphertext, and simnet remembers what went into each one, to open it when the chain would.
Nothing is changed in what the SDK computes or returns.

When that is depends on the round. The SDK predicts the reveal epoch's block and then aims three blocks
past it (`SECURITY_BLOCK_OFFSET` in bittensor-core), so that the round is on the chain by then. The weights
are therefore stored just after that epoch is computed, and count from the next one.
"""

from __future__ import annotations

import functools
import hashlib
import math
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

import bittensor_core

KEEP = 20_000  # commits remembered, oldest forgotten first
DRAND_GENESIS, DRAND_PERIOD = 1_692_803_367, 3  # drand quicknet, seconds


@dataclass(frozen=True)
class Payload:
    """What the chain finds inside a timelocked commit (subtensor's `WeightsTlockPayload`)."""

    hotkey: bytes
    uids: tuple[int, ...]
    values: tuple[int, ...]
    version_key: int
    opens_at: int  # the first block by which the commit's drand round is out


_payloads: OrderedDict[bytes, Payload] = OrderedDict()


def _digest(commit) -> bytes:
    return hashlib.blake2b(bytes(commit), digest_size=32).digest()


def watch() -> None:
    """Remember the plaintext of every weight commit the SDK encrypts in this process."""
    encrypt = bittensor_core.get_encrypted_commit_v2
    if getattr(encrypt, "_simnet", False):
        return

    @functools.wraps(encrypt)
    def watched(*args, **kwargs):
        commit, reveal_round = encrypt(*args, **kwargs)
        if not args:  # the SDK passes everything by name
            # the SDK counts from the wall clock, simnet in blocks: turn the wait back into blocks
            wait = DRAND_GENESIS + reveal_round * DRAND_PERIOD - time.time()
            opens_at = int(kwargs["current_block"]) + max(0, math.ceil(wait / float(kwargs["block_time"])))
            _payloads[_digest(commit)] = Payload(bytes(kwargs["hotkey"]), tuple(kwargs["uids"]),
                                                 tuple(kwargs["weights"]), int(kwargs["version_key"]), opens_at)
            while len(_payloads) > KEEP:
                _payloads.popitem(last=False)
        return commit, reveal_round

    watched._simnet = True
    bittensor_core.get_encrypted_commit_v2 = watched


def open_commit(commit) -> Optional[Payload]:
    return _payloads.get(_digest(commit))
