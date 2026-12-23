"""Opening the SDK's timelocked weight commits without the drand network.

With commit-reveal on, `SetWeights` encrypts the weights to a future round of the drand beacon, and
the chain decrypts them once that round's signature is published. An offline chain never gets the
signature. So simnet watches the SDK's own encryption call: the SDK still encrypts for real and submits
the real ciphertext, and simnet remembers what went into each one, to open it when the chain would.
Nothing is changed in what the SDK computes or returns.

When that is depends on the round. The SDK predicts the block at which the reveal epoch starts and aims
three blocks past it (`SECURITY_BLOCK_OFFSET` in bittensor-core). The chain computes the epoch in that
starting block, so the weights are stored just after it and count from the next one.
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


_payloads: OrderedDict[bytes, Payload] = OrderedDict()  # weight commits
_messages: OrderedDict[bytes, bytes] = OrderedDict()  # everything else: the digest of a ciphertext -> its plaintext


def _digest(commit) -> bytes:
    return hashlib.blake2b(bytes(commit), digest_size=32).digest()


def _keep(store: OrderedDict, ciphertext, value) -> None:
    store[_digest(ciphertext)] = value
    while len(store) > KEEP:
        store.popitem(last=False)


def seconds_until(reveal_round: int) -> float:
    return DRAND_GENESIS + reveal_round * DRAND_PERIOD - time.time()


def blocks_until(reveal_round: int, block_time: float = 12.0) -> int:
    """The SDK counts from the wall clock, simnet in blocks: a wait for a drand round, turned into blocks."""
    return max(0, math.ceil(seconds_until(reveal_round) / block_time))


def _watch(name: str, remember) -> None:
    """Call `remember(result, *args, **kwargs)` after each call of a `bittensor_core` function."""
    encrypt = getattr(bittensor_core, name)
    if getattr(encrypt, "_simnet", False):
        return

    @functools.wraps(encrypt)
    def watched(*args, **kwargs):
        result = encrypt(*args, **kwargs)
        remember(result, *args, **kwargs)
        return result

    watched._simnet = True
    setattr(bittensor_core, name, watched)


def _remember_weights(result, *args, **kwargs) -> None:
    if args:
        return  # the SDK passes everything by name
    commit, reveal_round = result
    opens_at = int(kwargs["current_block"]) + blocks_until(reveal_round, float(kwargs["block_time"]))
    _keep(_payloads, commit, Payload(bytes(kwargs["hotkey"]), tuple(kwargs["uids"]), tuple(kwargs["weights"]),
                                     int(kwargs["version_key"]), opens_at))


def _remember_message(result, data, *args, **kwargs) -> None:
    envelope = result[0]  # the chain takes it as it is, or the ciphertext inside it
    _keep(_messages, envelope, bytes(data))
    _keep(_messages, bittensor_core.inner_ciphertext(envelope), bytes(data))


def _remember_string(result, data, *args, **kwargs) -> None:
    """`get_encrypted_commitment` seals a SCALE string: its length as a compact integer, then its bytes."""
    raw = data.encode()
    n = len(raw) << 2
    prefix = n.to_bytes(1, "little") if n < 1 << 8 else (n | 1).to_bytes(2, "little") if n < 1 << 16 else (n | 2).to_bytes(4, "little")
    _keep(_messages, result[0], prefix + raw)


def watch() -> None:
    """Remember the plaintext of everything the SDK timelocks in this process."""
    _watch("get_encrypted_commit_v2", _remember_weights)
    _watch("encrypt_at_round", _remember_message)
    _watch("encrypt", _remember_message)
    _watch("get_encrypted_commitment", _remember_string)


def open_commit(commit) -> Optional[Payload]:
    return _payloads.get(_digest(commit))


def open_message(ciphertext) -> Optional[bytes]:
    return _messages.get(_digest(ciphertext))
