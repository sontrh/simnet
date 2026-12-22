"""Call handlers: each checks what the chain checks, changes state, and returns events.

A handler raises DispatchFailed with the chain's error name when it refuses a call. Checks follow
subtensor's dispatchables in the order the chain applies them; where simnet simplifies (no AMM: one
TAO stakes as one alpha; a fixed burn price), the docstring says so.
"""

from __future__ import annotations

from typing import Callable

from bittensor.intents.hyperparameters import OWNER_HYPERPARAMETERS

from .errors import DispatchFailed, NotSimulated
from .state import U16_MAX, Axon, Neuron, State, Subnet

Handler = Callable[[State, str, dict], list[dict]]
HANDLERS: dict[tuple[str, str], Handler] = {}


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


def check_weights(state: State, subnet: Subnet, origin: str, dests: list[int], weights: list[int], version_key: int) -> int:
    """The checks of subtensor's do_set_weights, in its order. Returns the caller's UID."""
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
    if limit and neuron.last_update > 0 and state.block - neuron.last_update < limit:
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


@handles("SubtensorModule", "set_weights", "set_mechanism_weights")
def set_weights(state: State, origin: str, p: dict) -> list[dict]:
    subnet = subnet_or_fail(state, p["netuid"], "MechanismDoesNotExist")
    if int(p.get("mecid", 0)) != 0:
        raise NotSimulated("sub-mechanisms (mecid > 0)")
    if subnet.hyper["commit_reveal_weights_enabled"]:
        raise DispatchFailed("CommitRevealEnabled")
    dests, weights = [int(d) for d in p["dests"]], [int(w) for w in p["weights"]]
    uid = check_weights(state, subnet, origin, dests, weights, int(p["version_key"]))
    top = max(weights) if weights else 0
    # the pallet max-upscales: the largest supplied weight is stored as u16::MAX
    subnet.weights[uid] = {d: (w * U16_MAX // top if top else 0) for d, w in zip(dests, weights) if w}
    subnet.neurons[uid].last_update = state.block
    return [event("SubtensorModule", "WeightsSet", netuid=subnet.netuid, uid=uid)]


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
    if target.startswith("extra:"):
        subnet.extra[target[6:]] = value
    else:
        subnet.hyper[target] = value
    if target == "tempo":
        subnet.last_step = state.block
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
