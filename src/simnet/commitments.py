"""The Commitments pallet: up to three short fields a hotkey publishes on a subnet, plain or timelocked.

`set_commitment` replaces what the hotkey had there. A timelocked field is opened by the chain once its
drand round is out: the plaintext moves to `RevealedCommitments`, which keeps the last ten. The paid
channels (`set_commitment_to`) are not modelled.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from . import timelock
from .calls import FAULTS, event, handles
from .errors import NotSimulated
from .reads import STORAGE, storage
from .state import State, Subnet

PALLET = "Commitments"
MAX_FIELDS = 3
MAX_SPACE = 3100  # bytes a hotkey may commit on a subnet in one epoch; each call counts for at least 100
MIN_SPACE = 100
MAX_REVEALS = 10
HASHES = ("BlakeTwo256", "Sha256", "Keccak256", "ShaThree256")
LIMITS = {"BigRaw": 512, "TimelockEncrypted": 1024, "TimelockRevealFailed": 1024}


@dataclass
class Field:
    variant: str
    data: bytes = b""
    reveal_round: int = 0
    opens_at: int = 0  # for a timelocked field: the block by which its round is out
    plaintext: bytes = b""

    def render(self) -> Any:
        """The field as the SDK reads it from the chain."""
        if self.variant in ("None", "ResetBondsFlag"):
            return self.variant
        if self.variant in ("TimelockEncrypted", "TimelockRevealFailed"):
            return {self.variant: {"encrypted": text(self.data), "reveal_round": self.reveal_round}}
        return {self.variant: text(self.data) if self.variant == "BigRaw" else "0x" + self.data.hex()}


@dataclass
class Commitment:
    block: int
    fields: list[Field]


def text(data: bytes) -> str:
    """Bytes of a length the type does not fix, as the SDK's transport renders them: text if they are, or hex."""
    try:
        return data.decode()
    except UnicodeDecodeError:
        return "0x" + data.hex()


def to_bytes(value: Any) -> bytes:
    if isinstance(value, str):
        return bytes.fromhex(value[2:]) if value.startswith("0x") else value.encode()
    return bytes(value)


def parse(info: dict) -> list[Field]:
    """The call's `CommitmentInfo`. What the chain's types cannot hold never reaches it, so it is a ValueError."""
    entries = list(info["fields"])
    if len(entries) > MAX_FIELDS:
        raise ValueError(f"a commitment has at most {MAX_FIELDS} fields, not {len(entries)}")
    return [parse_field(entry) for entry in entries]


def parse_field(entry: Any) -> Field:
    if entry in ("None", "ResetBondsFlag"):
        return Field(entry)
    if not isinstance(entry, dict) or len(entry) != 1:
        raise ValueError(f"a commitment field is one {{variant: value}}, not {entry!r}")
    variant, value = next(iter(entry.items()))
    if variant in ("None", "ResetBondsFlag"):
        return Field(variant)
    if variant in ("TimelockEncrypted", "TimelockRevealFailed"):
        field = Field(variant, to_bytes(value["encrypted"]), int(value["reveal_round"]))
    else:
        field = Field(variant, to_bytes(value))
    size = len(field.data)
    if variant in LIMITS:
        fits, limit = size <= LIMITS[variant], f"at most {LIMITS[variant]}"
    elif variant in HASHES:
        fits, limit = size == 32, "32"
    elif variant.startswith("Raw") and variant[3:].isdigit() and int(variant[3:]) <= 128:
        fits, limit = size == int(variant[3:]), variant[3:]
    else:
        raise ValueError(f"unknown commitment field {variant}")
    if not fits:
        raise ValueError(f"{variant} holds {limit} bytes, not {size}")
    return field


def space(state: State, subnet: Subnet, origin: str, fields: list[Field]) -> int:
    """The bytes the hotkey will have used this epoch after this call."""
    epoch, used = subnet.commitment_space.get(origin, (None, 0))
    size = sum(len(field.data) for field in fields)
    return (used if epoch == subnet.epoch_index else 0) + max(MIN_SPACE, size)


def fault(state: State, origin: str, p: dict) -> Optional[str]:
    """What the runtime checks before it lets the call into a block."""
    subnet = state.subnets.get(int(p["netuid"]))
    if subnet is None:
        return "SubnetNotExists"
    if subnet.uid_of(origin) is None:
        return "HotKeyNotRegisteredInSubNet"
    fields = parse(p["info"])
    if any(field.variant == "TimelockRevealFailed" for field in fields):
        return "TimelockRevealFailedNotAllowed"
    if space(state, subnet, origin, fields) > MAX_SPACE:
        return "SpaceLimitExceeded"
    return None


FAULTS[(PALLET, "set_commitment")] = fault


@handles(PALLET, "set_commitment")
def set_commitment(state: State, origin: str, p: dict) -> list[dict]:
    subnet = state.subnets[int(p["netuid"])]
    fields = parse(p["info"])
    sealed = [field for field in fields if field.variant == "TimelockEncrypted"]
    for field in sealed:
        plaintext = timelock.open_message(field.data)
        if plaintext is None:
            raise NotSimulated("opening a timelocked commitment that this process's bittensor did not encrypt")
        field.plaintext, field.opens_at = plaintext, state.block + timelock.blocks_until(field.reveal_round)
    subnet.commitment_space[origin] = (subnet.epoch_index, space(state, subnet, origin, fields))
    if any(field.variant == "ResetBondsFlag" for field in fields):
        reset_bonds(subnet, origin)
    subnet.commitments[origin] = Commitment(state.block, fields)
    if sealed:
        return [event(PALLET, "TimelockCommitment", netuid=subnet.netuid, who=origin, reveal_round=sealed[0].reveal_round)]
    return [event(PALLET, "Commitment", netuid=subnet.netuid, who=origin)]


def reset_bonds(subnet: Subnet, hotkey: str) -> None:
    """Forget every validator's bonds with this miner, where the owner allows it."""
    if subnet.hyper["bonds_reset_enabled"] and int(subnet.hyper["epoch_consensus"]) != 1:
        uid = subnet.uid_of(hotkey)
        for row in subnet.bonds.values():
            row.pop(uid, None)


def reveal(state: State, subnet: Subnet) -> None:
    """Open the timelocked fields whose round is out. A commitment left with no field is removed."""
    for hotkey, commitment in list(subnet.commitments.items()):
        due = [f for f in commitment.fields if f.variant == "TimelockEncrypted" and f.opens_at <= state.block]
        if not due:
            continue
        revealed = subnet.revealed_commitments.setdefault(hotkey, [])
        revealed += [(field.plaintext, state.block) for field in due]
        del revealed[:-MAX_REVEALS]
        commitment.fields = [field for field in commitment.fields if field not in due]
        if not commitment.fields:
            del subnet.commitments[hotkey]


def per_hotkey(item: str, rows) -> None:
    """A storage map keyed by netuid, then hotkey."""

    def fn(state: State, params: tuple):
        subnet = state.subnets.get(int(params[0])) if params else None
        found = rows(subnet) if subnet else {}
        return sorted(found.items()) if len(params) < 2 else found.get(str(params[1]))

    STORAGE[(PALLET, item)] = fn


per_hotkey("CommitmentOf", lambda s: {
    hotkey: {"deposit": 0, "block": c.block, "info": {"fields": [field.render() for field in c.fields]}}
    for hotkey, c in s.commitments.items()})
per_hotkey("RevealedCommitments", lambda s: {
    hotkey: [(text(data), block) for data, block in entries] for hotkey, entries in s.revealed_commitments.items()})
per_hotkey("UsedSpaceOf", lambda s: {
    hotkey: {"last_epoch": epoch, "used_space": used} for hotkey, (epoch, used) in s.commitment_space.items()})


@storage(PALLET, "MaxSpace")
def max_space(state: State, params: tuple):
    return MAX_SPACE
