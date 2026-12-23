"""Chain state: plain Python data that the renderers read and the call handlers change."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

RAO = 10**9  # rao per TAO (and per alpha)
U16_MAX = 65535
COMMIT_REVEAL_VERSION = 4  # CommitRevealWeightsVersion
MAX_UNREVEALED = 10  # unrevealed weight commits a hotkey may have

# Hyperparameters of a new simulated subnet, with the type tag the runtime API uses for each.
# Values are simnet's defaults, chosen to make tests fast and predictable (short tempo, no
# commit-reveal); set any of them per subnet. Names and tags match `get_subnet_hyperparams_v3`.
HYPERPARAMETERS: dict[str, tuple[str, object]] = {
    "epoch_consensus": ("U16", 0),  # 0 = Yuma, 1 = Null
    "kappa": ("U16", 32767),
    "immunity_period": ("U16", 5000),
    "min_allowed_weights": ("U16", 1),
    "max_weights_limit": ("U16", U16_MAX),
    "tempo": ("U16", 100),
    "weights_version": ("U64", 0),
    "weights_rate_limit": ("U64", 50),  # below the tempo, so a validator can set weights every epoch
    "activity_cutoff": ("U64", 5000),
    "activity_cutoff_factor": ("U32", 50000),
    "registration_allowed": ("Bool", True),
    "target_regs_per_interval": ("U16", 2),
    "min_burn": ("TaoBalance", 500_000),
    "max_burn": ("TaoBalance", 100 * RAO),
    "burn_half_life": ("U16", 360),
    "burn_increase_mult": ("U64F64", {"bits": 2 << 64}),
    "bonds_moving_avg": ("U64", 900_000),
    "max_regs_per_block": ("U16", 1),
    "serving_rate_limit": ("U64", 50),
    "max_validators": ("U16", 64),
    "commit_reveal_period": ("U64", 1),
    "commit_reveal_weights_enabled": ("Bool", False),
    "alpha_high": ("U16", 58982),
    "alpha_low": ("U16", 45875),
    "liquid_alpha_enabled": ("Bool", False),
    "alpha_sigmoid_steepness": ("I32F32", {"bits": 1000 << 32}),
    "yuma_version": ("U16", 2),
    "subnet_is_active": ("Bool", False),
    "transfers_enabled": ("Bool", True),
    "bonds_reset_enabled": ("Bool", False),
    "user_liquidity_enabled": ("Bool", False),
    "owner_cut_enabled": ("Bool", True),
    "owner_emission": ("U64", 0),
    "validator_emission": ("U64", 0),
    "miner_emission": ("U64", 0),
    "owner_cut_auto_lock_enabled": ("Bool", False),
    "min_childkey_take": ("U16", 0),
    "collateral_lock_share": ("U16", 0),
    "collateral_drain_ratio": ("U64F64", {"bits": 1 << 64}),
    "gamma_enabled": ("Bool", False),
}

# Hyperparameters that are not in `get_subnet_hyperparams_v3` but that the chain keeps per subnet.
EXTRA_DEFAULTS: dict[str, object] = {
    "max_uids": 256,
    "burn": 1 * RAO,  # current burned-registration cost
    "difficulty": 10_000_000,
    "rho": 10,
    "adjustment_interval": 100,
    "alpha_emission_per_block": 1 * RAO,  # alpha minted per block for this subnet, paid out each epoch
}


@dataclass
class Axon:
    block: int = 0
    version: int = 0
    ip: int = 0
    port: int = 0
    ip_type: int = 0
    protocol: int = 0

    def as_dict(self) -> dict:
        return {
            "block": self.block, "version": self.version, "ip": self.ip, "port": self.port,
            "ip_type": self.ip_type, "protocol": self.protocol, "placeholder1": 0, "placeholder2": 0,
        }


@dataclass
class Neuron:
    uid: int
    hotkey: str
    coldkey: str
    registered_at: int
    last_update: int
    axon: Axon = field(default_factory=Axon)
    validator_permit: bool = False
    # results of the last epoch, as u16 fractions (incentive, ...) or rao (emission)
    rank: int = 0
    trust: int = 0
    consensus: int = 0
    incentive: int = 0
    dividends: int = 0
    validator_trust: int = 0
    emission: int = 0
    pruning_score: int = U16_MAX


@dataclass
class Commit:
    """Weights committed but not yet revealed: a timelocked ciphertext, or the hash of a manual commit."""

    hotkey: str
    block: int
    epoch: int
    sealed: bytes  # the ciphertext, or the 32-byte hash
    reveal_round: int = 0


@dataclass
class Subnet:
    netuid: int
    owner_hotkey: str
    owner_coldkey: str
    registered_at: int
    name: str = ""
    symbol: str = "α"
    hyper: dict[str, object] = field(default_factory=lambda: {k: v for k, (_, v) in HYPERPARAMETERS.items()})
    extra: dict[str, object] = field(default_factory=lambda: dict(EXTRA_DEFAULTS))
    neurons: list[Neuron] = field(default_factory=list)
    # weights[validator uid] = {miner uid: u16 weight}, as stored by the chain (not normalised)
    weights: dict[int, dict[int, int]] = field(default_factory=dict)
    # bonds[validator uid] = {miner uid: u16 bond}
    bonds: dict[int, dict[int, int]] = field(default_factory=dict)
    last_step: int = 0  # block of the last epoch that ran
    last_epoch: int = 0  # the block the epoch schedule counts from; also moved by setting the tempo
    epoch_index: int = 0  # epochs since the subnet was registered
    timelocked: list[Commit] = field(default_factory=list)  # opened by the chain in the reveal epoch
    hashed: list[Commit] = field(default_factory=list)  # revealed by their validator in the reveal epoch
    commitments: dict[str, object] = field(default_factory=dict)  # hotkey -> commitments.Commitment
    revealed_commitments: dict[str, list[tuple[bytes, int]]] = field(default_factory=dict)  # hotkey -> (plaintext, block)
    commitment_space: dict[str, tuple[int, int]] = field(default_factory=dict)  # hotkey -> (epoch, bytes used in it)
    started: bool = False

    def epoch_due(self, block: int) -> bool:
        tempo = int(self.hyper["tempo"])
        return tempo > 0 and block - self.last_epoch >= tempo

    def expired(self, commit: Commit, current_epoch: int) -> bool:
        return current_epoch > commit.epoch + int(self.hyper["commit_reveal_period"])

    def uid_of(self, hotkey: str) -> int | None:
        for n in self.neurons:
            if n.hotkey == hotkey:
                return n.uid
        return None


@dataclass
class State:
    block: int = 1
    balances: dict[str, int] = field(default_factory=dict)  # coldkey -> free rao
    hotkey_owner: dict[str, str] = field(default_factory=dict)  # hotkey -> coldkey
    # alpha stake in rao, keyed (hotkey, coldkey, netuid)
    stake: dict[tuple[str, str, int], int] = field(default_factory=dict)
    subnets: dict[int, Subnet] = field(default_factory=dict)
    # last block each (netuid, hotkey) served an axon, for the serving rate limit
    served_at: dict[tuple[int, str], int] = field(default_factory=dict)
    total_issuance: int = 0
    network_lock_cost: int = 1000 * RAO
    start_call_delay: int = 10
    stake_threshold: int = 0  # StakeThreshold: stake weight below it counts as zero in epochs (mainnet: 1000 alpha)
    sudo_key: str = ""  # Sudo.Key: the account whose Sudo.sudo calls run as root (Chain sets //Alice, as on localnet)

    def snapshot(self) -> "State":
        return copy.deepcopy(self)

    def hotkey_stake(self, hotkey: str, netuid: int) -> int:
        return sum(v for (hk, _ck, n), v in self.stake.items() if hk == hotkey and n == netuid)
