"""Call handlers: each checks what the chain checks, changes state, and returns events.

A handler raises DispatchFailed with the chain's error name when it refuses a call. Checks follow
subtensor's dispatchables in the order the chain applies them; where simnet simplifies (no AMM: one
TAO stakes as one alpha; a fixed burn price), the docstring says so.
"""

from __future__ import annotations

import hashlib
from typing import Callable

from bittensor.intents.hyperparameters import OWNER_HYPERPARAMETERS
from bittensor.sp_core import ss58_decode

from . import timelock
from .errors import DispatchFailed, NotSimulated
from .state import COMMIT_REVEAL_VERSION, MAX_UNREVEALED, U16_MAX, Axon, Commit, Neuron, State, Subnet

Handler = Callable[[State, str, dict], list[dict]]
HANDLERS: dict[tuple[str, str], Handler] = {}
# (module, function) -> the reason a call cannot succeed, or None: checks the runtime makes before the block
FAULTS: dict[tuple[str, str], Callable[[State, str, dict], "str | None"]] = {}


def handles(module: str, *functions: str):
    def register(fn: Handler) -> Handler:
        for function in functions:
            HANDLERS[(module, function)] = fn
        return fn

    return register


def event(module: str, name: str, /, **attributes) -> dict:
    return {"event": {"module_id": module, "event_id": name, "attributes": attributes}}


def account(value) -> str:
    """MultiAddress / AccountId params arrive as an SS58 string or {'Id': ss58}."""
    if isinstance(value, dict):
        value = value.get("Id", next(iter(value.values())))
    return str(value)


def subnet_or_fail(state: State, netuid: int, error: str = "SubnetNotExists") -> Subnet:
    subnet = state.subnets.get(int(netuid))
    if subnet is None:
        raise DispatchFailed(error)
    return subnet


def debit(state: State, coldkey: str, amount: int, error: str, pallet: str = "SubtensorModule") -> None:
    if state.balances.get(coldkey, 0) < amount:
        raise DispatchFailed(error, pallet)
    state.balances[coldkey] -= amount


# Balances ---------------------------------------------------------------------------------------


@handles("Balances", "transfer_keep_alive", "transfer_allow_death")
def transfer(state: State, origin: str, p: dict) -> list[dict]:
    dest, amount = account(p["dest"]), int(p["value"])
    debit(state, origin, amount, "InsufficientBalance", "Balances")
    state.balances[dest] = state.balances.get(dest, 0) + amount
    return [event("Balances", "Transfer", **{"from": origin, "to": dest, "amount": amount})]


@handles("Balances", "transfer_all")
def transfer_all(state: State, origin: str, p: dict) -> list[dict]:
    return transfer(state, origin, {"dest": p["dest"], "value": state.balances.get(origin, 0)})


# Subnets and registration ------------------------------------------------------------------------


def append_neuron(state: State, subnet: Subnet, hotkey: str, coldkey: str) -> int:
    """Give the hotkey a UID: a free one, or the pruned neuron's (lowest pruning score, not immune)."""
    block = state.block
    if len(subnet.neurons) < int(subnet.extra["max_uids"]):
        uid = len(subnet.neurons)
        subnet.neurons.append(Neuron(uid, hotkey, coldkey, registered_at=block, last_update=block))
        return uid
    immunity = int(subnet.hyper["immunity_period"])
    candidates = [n for n in subnet.neurons if block - n.registered_at >= immunity and n.hotkey != subnet.owner_hotkey]
    if not candidates:
        raise DispatchFailed("NoNeuronIdAvailable")
    pruned = min(candidates, key=lambda n: (n.pruning_score, n.registered_at, n.uid))
    uid = pruned.uid
    subnet.neurons[uid] = Neuron(uid, hotkey, coldkey, registered_at=block, last_update=block)
    for left in (subnet.commitments, subnet.revealed_commitments, subnet.commitment_space):
        left.pop(pruned.hotkey, None)
    subnet.weights.pop(uid, None)
    subnet.bonds.pop(uid, None)
    for row in list(subnet.weights.values()) + list(subnet.bonds.values()):
        row.pop(uid, None)
    return uid


def claim_hotkey(state: State, hotkey: str, coldkey: str) -> None:
    owner = state.hotkey_owner.setdefault(hotkey, coldkey)
    if owner != coldkey:
        raise DispatchFailed("NonAssociatedColdKey")


@handles("SubtensorModule", "register_network")
def register_network(state: State, origin: str, p: dict) -> list[dict]:
    hotkey = account(p["hotkey"])
    if state.hotkey_owner.get(hotkey, origin) != origin:
        raise DispatchFailed("NonAssociatedColdKey")
    debit(state, origin, state.network_lock_cost, "CannotAffordLockCost")
    netuid = next(n for n in range(1, 1 << 16) if n not in state.subnets)
    state.hotkey_owner[hotkey] = origin
    subnet = Subnet(netuid, owner_hotkey=hotkey, owner_coldkey=origin, registered_at=state.block, name=f"subnet {netuid}")
    subnet.last_step = state.block
    subnet.last_epoch = state.block - netuid % max(1, int(subnet.hyper["tempo"]))  # the chain staggers subnets
    subnet.hyper["yuma_version"] = 3  # init_new_network turns Yuma 3 on for every new subnet
    subnet.extra["locked"] = state.network_lock_cost
    state.subnets[netuid] = subnet
    append_neuron(state, subnet, hotkey, origin)
    return [event("SubtensorModule", "NetworkAdded", netuid=netuid, modality=0)]


@handles("SubtensorModule", "start_call")
def start_call(state: State, origin: str, p: dict) -> list[dict]:
    subnet = subnet_or_fail(state, p["netuid"])
    if origin != subnet.owner_coldkey:
        raise DispatchFailed("BadOrigin")  # ensure_subnet_owner
    if subnet.started:
        raise DispatchFailed("FirstEmissionBlockNumberAlreadySet")
    if state.block < subnet.registered_at + state.start_call_delay:
        raise DispatchFailed("StartCallNotReady")
    subnet.started = True
    subnet.hyper["subnet_is_active"] = True
    return [event("SubtensorModule", "FirstEmissionBlockNumberSet", netuid=subnet.netuid, block=state.block + 1)]


@handles("SubtensorModule", "burned_register")
def burned_register(state: State, origin: str, p: dict) -> list[dict]:
    """Registration at the subnet's current burn price. simnet keeps the price fixed (no adjustment)."""
    subnet = subnet_or_fail(state, p["netuid"])
    hotkey = account(p["hotkey"])
    if not subnet.hyper["registration_allowed"]:
        raise DispatchFailed("SubNetRegistrationDisabled")
    if subnet.uid_of(hotkey) is not None:
        raise DispatchFailed("HotKeyAlreadyRegisteredInSubNet")
    if state.hotkey_owner.get(hotkey, origin) != origin:
        raise DispatchFailed("NonAssociatedColdKey")
    burn = int(subnet.extra["burn"])
    debit(state, origin, burn, "NotEnoughBalanceToStake")
    state.total_issuance -= burn
    claim_hotkey(state, hotkey, origin)
    uid = append_neuron(state, subnet, hotkey, origin)
    return [event("SubtensorModule", "NeuronRegistered", netuid=subnet.netuid, uid=uid, hotkey=hotkey)]


@handles("SubtensorModule", "register_limit")
def register_limit(state: State, origin: str, p: dict) -> list[dict]:
    """`burned_register`, refused when the current price is above the caller's limit."""
    if int(p["netuid"]) == 0:
        raise DispatchFailed("RegistrationNotPermittedOnRootSubnet")
    subnet = subnet_or_fail(state, p["netuid"])
    if int(subnet.extra["burn"]) > int(p["limit_price"]):
        raise DispatchFailed("RegistrationPriceLimitExceeded")
    return burned_register(state, origin, p)


@handles("SubtensorModule", "serve_axon")
def serve_axon(state: State, origin: str, p: dict) -> list[dict]:
    subnet = subnet_or_fail(state, p["netuid"], "MechanismDoesNotExist")
    uid = subnet.uid_of(origin)
    if uid is None:
        raise DispatchFailed("HotKeyNotRegisteredInNetwork")
    if int(p["ip_type"]) not in (4, 6):
        raise DispatchFailed("InvalidIpType")
    if int(p["port"]) == 0:
        raise DispatchFailed("InvalidPort")
    last = state.served_at.get((subnet.netuid, origin))
    if last is not None and state.block - last < int(subnet.hyper["serving_rate_limit"]):
        raise DispatchFailed("ServingRateLimitExceeded")
    state.served_at[(subnet.netuid, origin)] = state.block
    subnet.neurons[uid].axon = Axon(
        block=state.block, version=int(p["version"]), ip=int(p["ip"]), port=int(p["port"]),
        ip_type=int(p["ip_type"]), protocol=int(p["protocol"]),
    )
    return [event("SubtensorModule", "AxonServed", netuid=subnet.netuid, hotkey=origin)]


# Staking ----------------------------------------------------------------------------------------


@handles("SubtensorModule", "add_stake", "add_stake_limit")
def add_stake(state: State, origin: str, p: dict) -> list[dict]:
    """Stake TAO into a subnet. simnet has no AMM: one TAO buys one alpha, and limit prices always fill."""
    subnet = subnet_or_fail(state, p["netuid"])
    hotkey, amount = account(p["hotkey"]), int(p["amount_staked"])
    if not subnet.started:
        raise DispatchFailed("SubtokenDisabled")
    if hotkey not in state.hotkey_owner:
        raise DispatchFailed("HotKeyAccountNotExists")
    if amount == 0:
        raise DispatchFailed("AmountTooLow")
    debit(state, origin, amount, "NotEnoughBalanceToStake")
    key = (hotkey, origin, subnet.netuid)
    state.stake[key] = state.stake.get(key, 0) + amount
    return [event("SubtensorModule", "StakeAdded", coldkey=origin, hotkey=hotkey, tao=amount, alpha=amount, netuid=subnet.netuid)]


@handles("SubtensorModule", "remove_stake", "remove_stake_limit")
def remove_stake(state: State, origin: str, p: dict) -> list[dict]:
    subnet = subnet_or_fail(state, p["netuid"])
    hotkey, amount = account(p["hotkey"]), int(p["amount_unstaked"])
    key = (hotkey, origin, subnet.netuid)
    if amount == 0:
        raise DispatchFailed("AmountTooLow")
    if state.stake.get(key, 0) < amount:
        raise DispatchFailed("NotEnoughStakeToWithdraw")
    state.stake[key] -= amount
    if state.stake[key] == 0:
        del state.stake[key]
    state.balances[origin] = state.balances.get(origin, 0) + amount
    return [event("SubtensorModule", "StakeRemoved", coldkey=origin, hotkey=hotkey, tao=amount, alpha=amount, netuid=subnet.netuid)]


# Weights ----------------------------------------------------------------------------------------


def check_weights(state: State, subnet: Subnet, origin: str, dests: list[int], weights: list[int], version_key: int,
                  revealed: bool = False) -> int:
    """The checks of subtensor's do_set_weights, in its order. Returns the caller's UID.

    Revealed weights skip the rate limit, which their commit already passed.
    """
    if len(dests) != len(weights):
        raise DispatchFailed("WeightVecNotEqualSize")
    uid = subnet.uid_of(origin)
    if uid is None:
        raise DispatchFailed("HotKeyNotRegisteredInSubNet")
    if version_key < int(subnet.hyper["weights_version"]):
        raise DispatchFailed("IncorrectWeightVersionKey")
    neuron = subnet.neurons[uid]
    limit = int(subnet.hyper["weights_rate_limit"])
    # as on chain and in the SDK's preflight: a neuron's LastUpdate starts at its registration block
    if not revealed and limit and neuron.last_update > 0 and state.block - neuron.last_update < limit:
        raise DispatchFailed("SettingWeightsTooFast")
    if len(set(dests)) != len(dests):
        raise DispatchFailed("DuplicateUids")
    n = len(subnet.neurons)
    if any(d < 0 or d >= n for d in dests):
        raise DispatchFailed("UidVecContainInvalidOne")
    self_only = dests == [uid]
    if not self_only and len(dests) < min(int(subnet.hyper["min_allowed_weights"]), n):
        raise DispatchFailed("WeightVecLengthIsLow")
    if len(dests) > n:
        raise DispatchFailed("UidsLengthExceedUidsInSubNet")
    if not self_only and not neuron.validator_permit:
        raise DispatchFailed("NeuronNoValidatorPermit")
    total = sum(weights)
    max_limit = int(subnet.hyper["max_weights_limit"])
    if not self_only and total and max_limit < U16_MAX and max(weights) * U16_MAX // total > max_limit:
        raise DispatchFailed("MaxWeightExceeded")
    return uid


SETS = ("set_weights", "set_mechanism_weights")
HASHES = ("commit_weights", "commit_mechanism_weights")
TIMELOCKS = ("commit_timelocked_weights", "commit_timelocked_mechanism_weights")
REVEALS = ("reveal_weights", "reveal_mechanism_weights")

# The guard's refusals that keep a name of their own; the chain reports every other one as BadRequest.
GUARD_NAMES = {
    "HotKeyNotRegisteredInSubNet": "HotKeyNotRegisteredInSubNet", "NoWeightsCommitFound": "NoWeightsCommitFound",
    "RevealTooEarly": "RevealTooEarly", "CommittingWeightsTooFast": "RateLimitExceeded",
    "SettingWeightsTooFast": "RateLimitExceeded", "SpaceLimitExceeded": "RateLimitExceeded",
    "SubnetNotExists": "SubnetNotExists",
}


def guard(state: State, origin: str, module: str, function: str, p: dict) -> None:
    """Refuse a weight or commitment call that cannot succeed before it enters a block, as runtime 601 does
    (497 did not).

    The chain then reports only a code, `BadRequest` for most reasons. simnet reports the same name and
    puts the reason in the message.
    """
    if module == "SubtensorModule" and function in SETS + HASHES + TIMELOCKS + REVEALS:
        reason = _weight_call_fault(state, origin, function, p)
    else:
        check = FAULTS.get((module, function))
        reason = check(state, origin, p) if check else None
    if reason:
        raise DispatchFailed(GUARD_NAMES.get(reason, "BadRequest"), detail=f"simnet: the reason is {reason}")


def _weight_call_fault(state: State, origin: str, function: str, p: dict) -> str | None:
    """The checks of subtensor's guards/check_weights.rs and check_rate_limits.rs, in their order."""
    subnet = state.subnets.get(int(p["netuid"]))
    uid = subnet.uid_of(origin) if subnet else None
    uids, values = p.get("dests", p.get("uids", [])), p.get("weights", p.get("values", []))
    if len(uids) != len(values):
        return "WeightVecNotEqualSize"
    if uid is None:
        return "HotKeyNotRegisteredInSubNet"
    neuron, h = subnet.neurons[uid], subnet.hyper
    if int(h["epoch_consensus"]) == 1 and not neuron.validator_permit:
        return "NeuronNoValidatorPermit"
    if len(uids) > len(subnet.neurons):
        return "UidsLengthExceedUidsInSubNet"
    on = bool(h["commit_reveal_weights_enabled"])
    if function in SETS:
        if on:
            return "CommitRevealEnabled"
        if int(p["version_key"]) < int(h["weights_version"]):
            return "IncorrectWeightVersionKey"
        if not neuron.validator_permit and [int(u) for u in uids] != [uid]:
            return "NeuronNoValidatorPermit"
    elif not on:
        return "CommitRevealDisabled"
    if function in TIMELOCKS and int(p["commit_reveal_version"]) != COMMIT_REVEAL_VERSION:
        return "IncorrectCommitRevealVersion"
    if function in REVEALS:
        sealed = _hash_of(origin, subnet, p)
        commit = next((c for c in subnet.hashed if c.hotkey == origin and c.sealed == sealed), None)
        if commit is None:
            return "NoWeightsCommitFound"
        if current_epoch(state, subnet) != commit.epoch + int(h["commit_reveal_period"]):
            return "RevealTooEarly"  # also when it is too late
        return None
    if neuron.last_update > 0 and state.block - neuron.last_update < int(h["weights_rate_limit"]):
        return "SettingWeightsTooFast" if function in SETS else "CommittingWeightsTooFast"
    return None


def main_mechanism(state: State, p: dict) -> Subnet:
    subnet = subnet_or_fail(state, p["netuid"], "MechanismDoesNotExist")
    if int(p.get("mecid", 0)) != 0:
        raise NotSimulated("sub-mechanisms (mecid > 0)")
    return subnet


def store_weights(subnet: Subnet, uid: int, dests: list[int], weights: list[int]) -> None:
    """The pallet max-upscales: the largest supplied weight is stored as u16::MAX."""
    top = max(weights) if weights else 0
    subnet.weights[uid] = {d: (w * U16_MAX // top if top else 0) for d, w in zip(dests, weights) if w}


@handles("SubtensorModule", "set_weights", "set_mechanism_weights")
def set_weights(state: State, origin: str, p: dict) -> list[dict]:
    subnet = main_mechanism(state, p)
    if subnet.hyper["commit_reveal_weights_enabled"]:
        raise DispatchFailed("CommitRevealEnabled")
    dests, weights = [int(d) for d in p["dests"]], [int(w) for w in p["weights"]]
    uid = check_weights(state, subnet, origin, dests, weights, int(p["version_key"]))
    store_weights(subnet, uid, dests, weights)
    subnet.neurons[uid].last_update = state.block
    return [event("SubtensorModule", "WeightsSet", netuid=subnet.netuid, uid=uid)]


# Commit-reveal ----------------------------------------------------------------------------------
#
# A commit made in epoch E takes effect in epoch E + commit_reveal_period. A timelocked commit is opened
# by the chain itself, just before that epoch runs; a hashed one by its validator, during that epoch.
# Either way the commit, not the reveal, counts as the validator's last update.


def current_epoch(state: State, subnet: Subnet) -> int:
    """The epoch a commit or reveal in this block belongs to: the next one if an epoch is due now."""
    return subnet.epoch_index + subnet.epoch_due(state.block)


def committer(state: State, subnet: Subnet, origin: str, version: int = COMMIT_REVEAL_VERSION) -> Neuron:
    """The checks common to both kinds of commit, in the chain's order."""
    uid = subnet.uid_of(origin)
    null_permit(subnet, uid)
    if not subnet.hyper["commit_reveal_weights_enabled"]:
        raise DispatchFailed("CommitRevealDisabled")
    if version != COMMIT_REVEAL_VERSION:
        raise DispatchFailed("IncorrectCommitRevealVersion")
    if uid is None:
        raise DispatchFailed("HotKeyNotRegisteredInSubNet")
    neuron = subnet.neurons[uid]
    if neuron.last_update > 0 and state.block - neuron.last_update < int(subnet.hyper["weights_rate_limit"]):
        raise DispatchFailed("CommittingWeightsTooFast")
    return neuron


def null_permit(subnet: Subnet, uid: int | None) -> None:
    """Under Null consensus only the permit holder may commit, reveal or set weights."""
    if int(subnet.hyper["epoch_consensus"]) != 1:
        return
    if uid is None:
        raise DispatchFailed("HotKeyNotRegisteredInSubNet")
    if not subnet.neurons[uid].validator_permit:
        raise DispatchFailed("NeuronNoValidatorPermit")


@handles("SubtensorModule", "commit_timelocked_weights", "commit_timelocked_mechanism_weights")
def commit_timelocked_weights(state: State, origin: str, p: dict) -> list[dict]:
    subnet = main_mechanism(state, p)
    neuron = committer(state, subnet, origin, int(p["commit_reveal_version"]))
    epoch, sealed = current_epoch(state, subnet), bytes(p["commit"])
    if sum(c.hotkey == origin and c.epoch == epoch for c in subnet.timelocked) >= MAX_UNREVEALED:
        raise DispatchFailed("TooManyUnrevealedCommits")
    if timelock.open_commit(sealed) is None:
        raise NotSimulated("a timelocked commit that the bittensor SDK did not encrypt in this process")
    subnet.timelocked.append(Commit(origin, state.block, epoch, sealed, int(p["reveal_round"])))
    neuron.last_update = state.block
    return [event("SubtensorModule", "TimelockedWeightsCommitted", who=origin, netuid=subnet.netuid,
                  commit_hash="0x" + hashlib.blake2b(sealed, digest_size=32).hexdigest(), reveal_round=int(p["reveal_round"]))]


def reveal_timelocked(state: State, subnet: Subnet) -> list[dict]:
    """Open the timelocked commits that are due at this block, before any epoch of this block runs.

    A commit can be opened during its reveal epoch, from the block its drand round is out. The chain tries
    at every block of that epoch and drops what is still sealed when the next one comes. A commit that no
    longer passes the checks of `set_weights` is dropped too, and its validator's old weights stay.
    """
    epoch = current_epoch(state, subnet)  # counts the one about to run
    due = epoch - int(subnet.hyper["commit_reveal_period"])
    opened, kept = [], []
    for commit in subnet.timelocked:
        payload = timelock.open_commit(commit.sealed)
        if commit.epoch > due or commit.epoch == due and payload and state.block < payload.opens_at:
            kept.append(commit)
            continue
        error = None
        if commit.epoch < due:
            error = "ExpiredWeightCommit"  # not a dispatch error: the chain removes it without a word
        elif payload is None or payload.hotkey != bytes(ss58_decode(commit.hotkey)):
            error = "HotkeyMismatch"  # not a dispatch error: the chain only logs it
        else:
            uids, values = list(payload.uids), list(payload.values)
            try:
                uid = check_weights(state, subnet, commit.hotkey, uids, values, payload.version_key, revealed=True)
                store_weights(subnet, uid, uids, values)
            except DispatchFailed as failure:
                error = failure.name
        opened.append({"block": state.block, "netuid": subnet.netuid, "hotkey": commit.hotkey,
                       "commit_block": commit.block, "error": error})
    subnet.timelocked = kept
    return opened


@handles("SubtensorModule", "commit_weights", "commit_mechanism_weights")
def commit_weights(state: State, origin: str, p: dict) -> list[dict]:
    subnet = main_mechanism(state, p)
    neuron = committer(state, subnet, origin)
    epoch = current_epoch(state, subnet)
    subnet.hashed = [c for c in subnet.hashed if c.hotkey != origin or not subnet.expired(c, epoch)]
    if sum(c.hotkey == origin for c in subnet.hashed) >= MAX_UNREVEALED:
        raise DispatchFailed("TooManyUnrevealedCommits")
    sealed = p["commit_hash"]
    sealed = bytes.fromhex(sealed.removeprefix("0x")) if isinstance(sealed, str) else bytes(sealed)
    subnet.hashed.append(Commit(origin, state.block, epoch, sealed))
    neuron.last_update = state.block
    return [event("SubtensorModule", "WeightsCommitted", who=origin, netuid=subnet.netuid, commit_hash="0x" + sealed.hex())]


@handles("SubtensorModule", "reveal_weights", "reveal_mechanism_weights")
def reveal_weights(state: State, origin: str, p: dict) -> list[dict]:
    subnet = subnet_or_fail(state, p["netuid"])
    main_mechanism(state, p)
    null_permit(subnet, subnet.uid_of(origin))
    if not subnet.hyper["commit_reveal_weights_enabled"]:
        raise DispatchFailed("CommitRevealDisabled")
    uids, values = [int(u) for u in p["uids"]], [int(v) for v in p["values"]]
    sealed = _hash_of(origin, subnet, p)
    epoch = current_epoch(state, subnet)
    mine = [c for c in subnet.hashed if c.hotkey == origin]
    live = [c for c in mine if not subnet.expired(c, epoch)]
    match = next((c for c in live if c.sealed == sealed), None)
    if match is None:
        if any(c.sealed == sealed for c in mine):
            raise DispatchFailed("ExpiredWeightCommit")
        raise DispatchFailed("InvalidRevealCommitHashNotMatch" if live else "NoWeightsCommitFound")
    if epoch != match.epoch + int(subnet.hyper["commit_reveal_period"]):
        raise DispatchFailed("RevealTooEarly")
    uid = check_weights(state, subnet, origin, uids, values, int(p["version_key"]), revealed=True)
    store_weights(subnet, uid, uids, values)
    later = live[live.index(match) + 1:]  # revealing one commit drops the validator's older ones
    subnet.hashed = [c for c in subnet.hashed if c.hotkey != origin or c in later]
    return [event("SubtensorModule", "WeightsSet", netuid=subnet.netuid, uid=uid),
            event("SubtensorModule", "WeightsRevealed", who=origin, netuid=subnet.netuid, commit_hash="0x" + sealed.hex())]


def _hash_of(origin: str, subnet: Subnet, p: dict) -> bytes:
    return weights_hash(origin, subnet.netuid, *([int(x) for x in p[k]] for k in ("uids", "values", "salt")), int(p["version_key"]))


def weights_hash(hotkey: str, netuid: int, uids: list[int], values: list[int], salt: list[int], version_key: int) -> bytes:
    """The hash a manual commit submits: BLAKE2b-256 of the SCALE-encoded weights and salt."""
    def compact(n: int) -> bytes:
        return bytes([n << 2]) if n < 64 else (n << 2 | 1).to_bytes(2, "little") if n < 1 << 14 else (n << 2 | 2).to_bytes(4, "little")

    def u16s(items: list[int]) -> bytes:
        return compact(len(items)) + b"".join(x.to_bytes(2, "little") for x in items)

    data = (bytes(ss58_decode(hotkey)) + netuid.to_bytes(2, "little") + u16s(uids) + u16s(values) + u16s(salt)
            + version_key.to_bytes(8, "little"))
    return hashlib.blake2b(data, digest_size=32).digest()


# Hyperparameters ---------------------------------------------------------------------------

ROOT = "<root>"  # the origin of a call dispatched by Sudo.sudo

# AdminUtils call parameter -> hyperparameter it sets (in Subnet.hyper, or Subnet.extra if marked)
ADMIN_SETTERS: dict[str, str] = {
    "tempo": "tempo",
    "weights_set_rate_limit": "weights_rate_limit",
    "enabled": "commit_reveal_weights_enabled",  # sudo_set_commit_reveal_weights_enabled
    "immunity_period": "immunity_period",
    "min_allowed_weights": "min_allowed_weights",
    "max_weight_limit": "max_weights_limit",
    "weights_version_key": "weights_version",
    "activity_cutoff": "activity_cutoff",
    "kappa": "kappa",
    "max_allowed_validators": "max_validators",
    "serving_rate_limit": "serving_rate_limit",
    "bonds_moving_average": "bonds_moving_avg",
    "registration_allowed": "registration_allowed",
    "epoch_consensus": "epoch_consensus",
    "max_allowed_uids": "extra:max_uids",
    "min_burn": "min_burn",
    "max_burn": "max_burn",
    "interval": "commit_reveal_period",  # sudo_set_commit_reveal_weights_interval
}
ENABLED_FLAGS = {
    "sudo_set_commit_reveal_weights_enabled": "commit_reveal_weights_enabled",
    "sudo_set_liquid_alpha_enabled": "liquid_alpha_enabled",
    "sudo_set_network_registration_allowed": "registration_allowed",
}
# Setters a subnet owner may call (the SDK's registry of owner hyperparameters); the rest need root.
OWNER_SETTERS = {method for method, _ in OWNER_HYPERPARAMETERS.values()}
MIN_TEMPO, MAX_TEMPO = 360, 50_400  # bounds on a tempo the owner sets; root may set any
# Global limits simnet does not model. Setting one to 0 (no limit) matches simnet; other values are not simulated.
UNMODELLED_LIMITS = {"sudo_set_network_rate_limit", "sudo_set_tx_rate_limit", "sudo_set_owner_hparam_rate_limit",
                     "sudo_set_admin_freeze_window"}


def admin_global(state: State, origin: str, function: str, p: dict) -> list[dict]:
    if origin != ROOT:
        raise DispatchFailed("BadOrigin")
    (value,) = p.values()
    if function == "sudo_set_start_call_delay":
        state.start_call_delay = int(value)
    elif int(value) != 0:
        raise NotSimulated(f"AdminUtils.{function} with a nonzero value")
    return []


def admin(state: State, origin: str, function: str, p: dict) -> list[dict]:
    if function == "sudo_set_start_call_delay" or function in UNMODELLED_LIMITS:
        return admin_global(state, origin, function, p)
    subnet = state.subnets.get(int(p["netuid"]))
    if origin != ROOT:
        # ensure_subnet_owner_or_root: anyone but the owner is a bad origin, as is the owner on a root-only setter
        if subnet is not None and origin != subnet.owner_coldkey or function not in OWNER_SETTERS:
            raise DispatchFailed("BadOrigin")
    if subnet is None:
        raise DispatchFailed("SubnetDoesNotExist", "AdminUtils")
    values = {k: v for k, v in p.items() if k != "netuid"}
    if function in ENABLED_FLAGS and len(values) == 1:
        target, value = ENABLED_FLAGS[function], next(iter(values.values()))
    elif len(values) == 1 and next(iter(values)) in ADMIN_SETTERS:
        name, value = next(iter(values.items()))
        target = ADMIN_SETTERS[name]
    else:
        raise NotSimulated(f"AdminUtils.{function}")
    if target == "tempo" and origin != ROOT and not MIN_TEMPO <= int(value) <= MAX_TEMPO:
        raise DispatchFailed("TempoOutOfBounds")
    if target == "commit_reveal_period" and not 1 <= int(value) <= 100:
        raise DispatchFailed("RevealPeriodTooSmall" if int(value) < 1 else "RevealPeriodTooLarge")
    if target.startswith("extra:"):
        subnet.extra[target[6:]] = value
    else:
        subnet.hyper[target] = value
    if target == "tempo":
        subnet.last_epoch = state.block
    return [event("AdminUtils", "HyperparameterSet", netuid=subnet.netuid, name=target)]


@handles("Sudo", "sudo")
def sudo(state: State, origin: str, p: dict) -> list[dict]:
    """Run the inner call as root. The real chain reports an inner failure in a Sudid event, which the
    SDK turns into a failed result with the inner error; simnet fails the call with that error directly."""
    if origin != state.sudo_key:
        raise DispatchFailed("BadSigner")  # the sudo transaction extension rejects it before it is included
    inner = p["call"]
    events = dispatch(state, ROOT, inner.module, inner.function, dict(inner.params))
    return events + [event("Sudo", "Sudid", sudo_result={"Ok": None})]


def dispatch(state: State, origin: str, module: str, function: str, params: dict) -> list[dict]:
    handler = HANDLERS.get((module, function))
    if origin == ROOT and module != "AdminUtils":
        raise NotSimulated(f"the root origin for {module}.{function}")
    if handler is not None:
        return handler(state, origin, params)
    if module == "AdminUtils" and function.startswith("sudo_set_"):
        return admin(state, origin, function, params)
    raise NotSimulated(f"the call {module}.{function}")
