"""Renderers: chain state as the plain decoded values the SDK reads.

STORAGE maps (module, item) to a function of (state, params). Each returns the value for one key, or
for a partial key the list of (remaining key, value) pairs that `query_map` returns. RUNTIME maps
(api, method) to a function of (state, params). Keys and value shapes follow what the live chain
returns; tests/test_shapes.py compares them with captures from mainnet.
"""

from __future__ import annotations

from typing import Any, Callable

from .state import COMMIT_REVEAL_VERSION, HYPERPARAMETERS, MAX_UNREVEALED, U16_MAX, State, Subnet

MISSING = object()  # a key the map does not contain (the chain's default applies)
StorageFn = Callable[[State, tuple], Any]
STORAGE: dict[tuple[str, str], StorageFn] = {}
RUNTIME: dict[tuple[str, str], Callable[[State, list], Any]] = {}


def storage(module: str, item: str):
    def register(fn):
        STORAGE[(module, item)] = fn
        return fn

    return register


def runtime(api: str, method: str):
    def register(fn):
        RUNTIME[(api, method)] = fn
        return fn

    return register


def per_subnet(module: str, item: str, value: Callable[[Subnet], Any], default: Any = None):
    """A storage map keyed by netuid alone."""

    def fn(state: State, params: tuple):
        if not params:
            return [(n, value(s)) for n, s in sorted(state.subnets.items())]
        subnet = state.subnets.get(int(params[0]))
        return default if subnet is None else value(subnet)

    STORAGE[(module, item)] = fn


def per_neuron(module: str, item: str, value: Callable[[Subnet, Any], Any]):
    """A per-subnet vector indexed by UID, as the chain stores LastUpdate, ValidatorPermit, ..."""
    per_subnet(module, item, lambda s: [value(s, n) for n in s.neurons], default=[])


def hyper(name: str) -> Callable[[Subnet], Any]:
    return lambda s: s.hyper[name]


S = "SubtensorModule"
for item, name in {
    "CommitRevealWeightsEnabled": "commit_reveal_weights_enabled",
    "WeightsSetRateLimit": "weights_rate_limit",
    "MinAllowedWeights": "min_allowed_weights",
    "MaxWeightsLimit": "max_weights_limit",
    "Tempo": "tempo",
    "ImmunityPeriod": "immunity_period",
    "WeightsVersionKey": "weights_version",
    "ActivityCutoff": "activity_cutoff",
    "Kappa": "kappa",
    "MaxAllowedValidators": "max_validators",
    "ServingRateLimit": "serving_rate_limit",
    "NetworkRegistrationAllowed": "registration_allowed",
    "BondsMovingAverage": "bonds_moving_avg",
    "RevealPeriodEpochs": "commit_reveal_period",
}.items():
    per_subnet(S, item, hyper(name))

per_subnet(S, "SubnetworkN", lambda s: len(s.neurons), default=0)
per_subnet(S, "MaxAllowedUids", lambda s: s.extra["max_uids"])
per_subnet(S, "Burn", lambda s: s.extra["burn"])
per_subnet(S, "MechanismCountCurrent", lambda s: 1, default=1)
per_subnet(S, "SubnetEpochConsensus", lambda s: "Null" if s.hyper["epoch_consensus"] == 1 else "Yuma", default="Yuma")
per_subnet(S, "CollateralLockShare", hyper("collateral_lock_share"), default=0)
per_subnet(S, "SubnetLocked", lambda s: s.extra.get("locked", 0), default=0)
per_subnet(S, "NetworkRegisteredAt", lambda s: s.registered_at, default=0)
per_subnet(S, "SubnetOwner", lambda s: s.owner_coldkey)
per_subnet(S, "SubnetOwnerHotkey", lambda s: s.owner_hotkey)
per_subnet(S, "NetworksAdded", lambda s: True, default=False)
per_subnet(S, "LastMechansimStepBlock", lambda s: s.last_step, default=0)
per_subnet(S, "LastEpochBlock", lambda s: s.last_epoch, default=0)
per_subnet(S, "SubnetEpochIndex", lambda s: s.epoch_index, default=0)
per_subnet(S, "PendingEpochAt", lambda s: 0, default=0)  # simnet has no owner-triggered or deferred epochs
per_subnet(S, "MaxTimelockedCommitsPerHotkey", lambda s: MAX_UNREVEALED, default=MAX_UNREVEALED)
STORAGE[(S, "CommitRevealWeightsVersion")] = lambda state, params: COMMIT_REVEAL_VERSION
STORAGE[("Sudo", "Key")] = lambda state, params: state.sudo_key or MISSING
per_subnet(S, "SubtokenEnabled", lambda s: s.started, default=False)
per_subnet(S, "SubnetName", lambda s: s.name.encode())
per_neuron(S, "LastUpdate", lambda s, n: n.last_update)
per_neuron(S, "ValidatorPermit", lambda s, n: n.validator_permit)
per_neuron(S, "Active", lambda s, n: True)
per_neuron(S, "Incentive", lambda s, n: n.incentive)
per_neuron(S, "Dividends", lambda s, n: n.dividends)
per_neuron(S, "Consensus", lambda s, n: n.consensus)
per_neuron(S, "Emission", lambda s, n: n.emission)
per_neuron(S, "ValidatorTrust", lambda s, n: n.validator_trust)
per_neuron(S, "PruningScores", lambda s, n: n.pruning_score)


@storage(S, "TokenSymbol")
def token_symbol(state: State, params: tuple):
    symbols = {0: "Τ".encode(), **{n: s.symbol.encode() for n, s in state.subnets.items()}}
    if not params:
        return sorted(symbols.items())
    return symbols.get(int(params[0]))


@storage(S, "Uids")
def uids(state: State, params: tuple):
    subnet = state.subnets.get(int(params[0])) if params else None
    if subnet is None:
        return [] if len(params) < 2 else None
    if len(params) == 1:
        return [(n.hotkey, n.uid) for n in subnet.neurons]
    return subnet.uid_of(str(params[1]))


@storage(S, "Keys")
def keys(state: State, params: tuple):
    subnet = state.subnets.get(int(params[0])) if params else None
    if subnet is None:
        return [] if len(params) < 2 else None
    if len(params) == 1:
        return [(n.uid, n.hotkey) for n in subnet.neurons]
    uid = int(params[1])
    return subnet.neurons[uid].hotkey if uid < len(subnet.neurons) else None


def weight_rows(rows: dict[int, dict[int, int]], params: tuple):
    if len(params) == 1:
        return [(uid, sorted(row.items())) for uid, row in sorted(rows.items())]
    return sorted(rows.get(int(params[1]), {}).items())


@storage(S, "Weights")
def weights(state: State, params: tuple):
    subnet = state.subnets.get(int(params[0])) if params else None
    return weight_rows(subnet.weights if subnet else {}, params)


@storage(S, "Bonds")
def bonds(state: State, params: tuple):
    subnet = state.subnets.get(int(params[0])) if params else None
    return weight_rows(subnet.bonds if subnet else {}, params)


@storage(S, "BlocksSinceLastStep")
def blocks_since_last_step(state: State, params: tuple):
    since = {n: min(state.block - s.last_epoch, int(s.hyper["tempo"]) + 1) for n, s in sorted(state.subnets.items())}
    return since.get(int(params[0]), 0) if params else list(since.items())


@storage(S, "TimelockedWeightCommits")
def timelocked_weight_commits(state: State, params: tuple):
    """Commits by epoch: (hotkey, commit block, ciphertext, drand round)."""
    subnet = state.subnets.get(int(params[0])) if params else None
    rows: dict[int, list] = {}
    for c in subnet.timelocked if subnet else []:
        rows.setdefault(c.epoch, []).append((c.hotkey, c.block, "0x" + c.sealed.hex(), c.reveal_round))
    return sorted(rows.items()) if len(params) < 2 else rows.get(int(params[1]), [])


@storage(S, "WeightCommits")
def weight_commits(state: State, params: tuple):
    """Manual commits by hotkey: (hash, commit epoch, commit block, 0)."""
    subnet = state.subnets.get(int(params[0])) if params else None
    rows: dict[str, list] = {}
    for c in subnet.hashed if subnet else []:
        rows.setdefault(c.hotkey, []).append(("0x" + c.sealed.hex(), c.epoch, c.block, 0))
    return sorted(rows.items()) if len(params) < 2 else rows.get(str(params[1]))


@storage(S, "Owner")
def owner(state: State, params: tuple):
    if not params:
        return sorted(state.hotkey_owner.items())
    return state.hotkey_owner.get(str(params[0]))


@storage(S, "TotalIssuance")
def total_issuance(state: State, params: tuple):
    return state.total_issuance


@storage("Balances", "TotalIssuance")
def balances_total_issuance(state: State, params: tuple):
    return state.total_issuance


@storage("System", "Account")
def system_account(state: State, params: tuple):
    def record(free: int) -> dict:
        return {"nonce": 0, "consumers": 0, "providers": 1, "sufficients": 0,
                "data": {"free": free, "reserved": 0, "frozen": 0, "flags": 0}}

    if not params:
        return [(ck, record(v)) for ck, v in sorted(state.balances.items())]
    return record(state.balances.get(str(params[0]), 0))


@storage(S, "Alpha")
def alpha(state: State, params: tuple):
    """Alpha stake keyed (hotkey, coldkey, netuid). simnet stores plain rao amounts."""
    rows = [((hk, ck, n), v) for (hk, ck, n), v in sorted(state.stake.items())]
    matched = [(k[len(params):], v) for k, v in rows if k[: len(params)] == tuple(params)]
    if len(params) == 3:
        return matched[0][1] if matched else 0
    return [(k[0] if len(k) == 1 else k, v) for k, v in matched]


@storage(S, "TotalHotkeyAlpha")
def total_hotkey_alpha(state: State, params: tuple):
    if len(params) == 2:
        return state.hotkey_stake(str(params[0]), int(params[1]))
    totals: dict[tuple[str, int], int] = {}
    for (hk, _ck, n), v in state.stake.items():
        totals[(hk, n)] = totals.get((hk, n), 0) + v
    rows = sorted(totals.items())
    if params:
        return [(n, v) for (hk, n), v in rows if hk == params[0]]
    return rows


@storage(S, "RootStakeUnlockInterval")
def root_stake_unlock_interval(state: State, params: tuple):
    return 0


@storage(S, "Lock")
def stake_locks(state: State, params: tuple):
    return [] if len(params) < 2 else None  # simnet has no stake locks


for item in ("CommitmentOf", "RevealedCommitments"):
    STORAGE[("Commitments", item)] = lambda state, params: [] if len(params) < 2 else None


# Runtime APIs -----------------------------------------------------------------------------------


def u16(value: float) -> int:
    return max(0, min(U16_MAX, int(round(value * U16_MAX))))


@runtime("SubnetInfoRuntimeApi", "get_subnet_hyperparams_v3")
def hyperparams(state: State, params: list):
    subnet = state.subnets.get(int(params[0]))
    if subnet is None:
        return None
    return [{"name": name, "value": {tag: subnet.hyper[name]}} for name, (tag, _) in HYPERPARAMETERS.items()]


def neuron_lite(state: State, subnet: Subnet, n) -> dict:
    stakers = sorted((ck, v) for (hk, ck, net), v in state.stake.items() if hk == n.hotkey and net == subnet.netuid)
    return {
        "hotkey": n.hotkey, "coldkey": n.coldkey, "uid": n.uid, "netuid": subnet.netuid, "active": True,
        "axon_info": n.axon.as_dict(),
        "prometheus_info": {"block": 0, "version": 0, "ip": 0, "port": 0, "ip_type": 0},
        "stake": [[ck, v] for ck, v in stakers] or [[n.coldkey, 0]],
        "rank": n.rank, "emission": n.emission, "incentive": n.incentive, "consensus": n.consensus,
        "trust": n.trust, "validator_trust": n.validator_trust, "dividends": n.dividends,
        "last_update": n.last_update, "validator_permit": n.validator_permit, "pruning_score": n.pruning_score,
    }


@runtime("NeuronInfoRuntimeApi", "get_neurons_lite")
def neurons_lite(state: State, params: list):
    subnet = state.subnets.get(int(params[0]))
    return [] if subnet is None else [neuron_lite(state, subnet, n) for n in subnet.neurons]


@runtime("NeuronInfoRuntimeApi", "get_neuron_lite")
def one_neuron_lite(state: State, params: list):
    subnet = state.subnets.get(int(params[0]))
    uid = int(params[1])
    if subnet is None or uid >= len(subnet.neurons):
        return None
    return neuron_lite(state, subnet, subnet.neurons[uid])


@runtime("SubnetInfoRuntimeApi", "get_metagraph")
def metagraph(state: State, params: list):
    subnet = state.subnets.get(int(params[0]))
    if subnet is None:
        return None
    s, h, ns = subnet, subnet.hyper, subnet.neurons
    stake = [state.hotkey_stake(n.hotkey, s.netuid) for n in ns]
    blocks_since = state.block - s.last_step
    return {
        "netuid": s.netuid, "name": list(s.name.encode()), "symbol": list(s.symbol.encode()),
        "identity": None,
        "network_registered_at": s.registered_at, "owner_hotkey": s.owner_hotkey, "owner_coldkey": s.owner_coldkey,
        "block": state.block, "tempo": h["tempo"], "last_step": s.last_step, "blocks_since_last_step": blocks_since,
        "subnet_emission": 0, "alpha_in": 0, "alpha_out": sum(stake), "tao_in": 0,
        "alpha_out_emission": 0, "alpha_in_emission": 0, "tao_in_emission": 0,
        "pending_alpha_emission": 0, "pending_root_emission": 0, "subnet_volume": 0,
        "moving_price": {"bits": 1 << 32}, "rho": s.extra["rho"], "kappa": h["kappa"],
        "min_allowed_weights": h["min_allowed_weights"], "max_weights_limit": h["max_weights_limit"],
        "weights_version": h["weights_version"], "weights_rate_limit": h["weights_rate_limit"],
        "activity_cutoff": h["activity_cutoff"], "max_validators": h["max_validators"],
        "num_uids": len(ns), "max_uids": s.extra["max_uids"], "burn": s.extra["burn"],
        "difficulty": s.extra["difficulty"], "registration_allowed": h["registration_allowed"],
        "pow_registration_allowed": False, "immunity_period": h["immunity_period"],
        "min_difficulty": s.extra["difficulty"], "max_difficulty": s.extra["difficulty"],
        "min_burn": h["min_burn"], "max_burn": h["max_burn"], "adjustment_alpha": 0,
        "adjustment_interval": s.extra["adjustment_interval"],
        "target_regs_per_interval": h["target_regs_per_interval"], "max_regs_per_block": h["max_regs_per_block"],
        "serving_rate_limit": h["serving_rate_limit"],
        "commit_reveal_weights_enabled": h["commit_reveal_weights_enabled"],
        "commit_reveal_period": h["commit_reveal_period"], "liquid_alpha_enabled": h["liquid_alpha_enabled"],
        "alpha_high": h["alpha_high"], "alpha_low": h["alpha_low"], "bonds_moving_avg": h["bonds_moving_avg"],
        "hotkeys": [n.hotkey for n in ns], "coldkeys": [n.coldkey for n in ns],
        "identities": [None for _ in ns], "axons": [n.axon.as_dict() for n in ns],
        "active": [True for _ in ns], "validator_permit": [n.validator_permit for n in ns],
        "pruning_score": [], "last_update": [n.last_update for n in ns],
        "emission": [n.emission for n in ns], "dividends": [n.dividends for n in ns],
        "incentives": [n.incentive for n in ns], "consensus": [n.consensus for n in ns],
        "trust": [], "rank": [], "block_at_registration": [n.registered_at for n in ns],
        "alpha_stake": stake, "tao_stake": [0 for _ in ns], "total_stake": stake,
        "tao_dividends_per_hotkey": [[n.hotkey, 0] for n in ns],
        "alpha_dividends_per_hotkey": [[n.hotkey, 0] for n in ns],
        "collateral_locked": [0 for _ in ns], "collateral_min": [0 for _ in ns],
        "collateral_earned": [0 for _ in ns],
    }


# Swap and stake info. simnet has no AMM: one alpha is worth one TAO on every subnet, without fees or
# slippage. Tests that depend on price movement need a local node.


@runtime("SwapRuntimeApi", "current_alpha_price")
def current_alpha_price(state: State, params):
    return 10**9 if int(params[0]) in state.subnets else None


@runtime("SwapRuntimeApi", "sim_swap_tao_for_alpha")
def sim_swap_tao_for_alpha(state: State, params):
    amount = int(params["tao"])
    return {"alpha_amount": amount, "tao_amount": amount, "tao_fee": 0, "alpha_fee": 0,
            "tao_slippage": 0, "alpha_slippage": 0}


@runtime("SwapRuntimeApi", "sim_swap_alpha_for_tao")
def sim_swap_alpha_for_tao(state: State, params):
    amount = int(params["alpha"])
    return {"alpha_amount": amount, "tao_amount": amount, "tao_fee": 0, "alpha_fee": 0,
            "tao_slippage": 0, "alpha_slippage": 0}


@runtime("StakeInfoRuntimeApi", "get_stake_info_for_hotkey_coldkey_netuid")
def stake_info(state: State, params):
    hotkey, coldkey, netuid = str(params[0]), str(params[1]), int(params[2])
    amount = state.stake.get((hotkey, coldkey, netuid))
    if amount is None:
        return None
    return {"hotkey": hotkey, "coldkey": coldkey, "netuid": netuid, "stake": amount, "locked": 0,
            "emission": 0, "tao_emission": 0, "drain": 0, "is_registered": True}
