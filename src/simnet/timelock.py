"""Opening the SDK's timelocked weight commits without the drand network.

With commit-reveal on, `SetWeights` encrypts the weights to a future round of the drand beacon, and
the chain decrypts them once that round's signature is published. An offline chain never gets the
signature. So simnet watches the SDK's own encryption call: the SDK still encrypts for real and submits
the real ciphertext, and simnet remembers what went into each one, to open it when the chain would.
Nothing is changed in what the SDK computes or returns.
"""

from __future__ import annotations

import functools
import hashlib
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

import bittensor_core

KEEP = 20_000  # commits remembered, oldest forgotten first


@dataclass(frozen=True)
class Payload:
    """What the chain finds inside a timelocked commit (subtensor's `WeightsTlockPayload`)."""

    hotkey: bytes
    uids: tuple[int, ...]
    values: tuple[int, ...]
    version_key: int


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
            _payloads[_digest(commit)] = Payload(bytes(kwargs["hotkey"]), tuple(kwargs["uids"]),
                                                 tuple(kwargs["weights"]), int(kwargs["version_key"]))
            while len(_payloads) > KEEP:
                _payloads.popitem(last=False)
        return commit, reveal_round

    watched._simnet = True
    bittensor_core.get_encrypted_commit_v2 = watched


def open_commit(commit) -> Optional[Payload]:
    return _payloads.get(_digest(commit))
