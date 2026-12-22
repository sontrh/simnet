"""The epoch: how a subnet turns weights and stake into consensus, incentive, dividends and emission.

A port of the Yuma epoch in subtensor's pallets/subtensor (run_epoch.rs), in plain Python over at most
a few hundred UIDs. Steps, in the chain's order:

1. Stake weight below the network's stake threshold counts as zero (not the owner's).
2. Validator permits: the epoch uses the permits held going in; the `max_validators` highest-stake
   neurons get the permits for the next epoch. The owner's hotkey always holds one.
3. Active stake: stake of permit holders that set weights within `activity_cutoff`, normalised.
   Weights: rows of permitted validators, self-weights removed (except the owner hotkey's), weights
   set before the miner registered removed, rows normalised. With commit-reveal, a validator's weights
   on a miner that registered after its oldest unrevealed commit are removed too.
4. Consensus per miner: the stake-weighted median (kappa) of the validators' weights.
5. Clipped weights: each weight capped at its miner's consensus. Validator trust is the clipped row sum.
6. Rank = stake-weighted clipped weights per miner; incentive is rank normalised.
7. Bonds, from the weights moved toward the clipped weights by `bonds_penalty`; bonds on miners
   registered since the previous epoch are dropped first.
   Yuma 2: those weights times stake, column-normalised, then an exponential moving average with the
   previous bonds (alpha = 1 - bonds_moving_avg / 1e6), column-normalised again.
   Yuma 3: each validator's own moving average of its weights, kept as fractions of 1. With liquid
   alpha, alpha varies per bond between alpha_low and alpha_high by a sigmoid of how far the weight is
   from the previous epoch's consensus (or, when selling, from the bond), and bonds on miners the
   validator no longer weights are dropped.
8. Dividends: Yuma 2, each validator's bonds times incentive; Yuma 3, its share of each miner's bonds
   times incentive, times its active stake. Normalised.
9. Emission for the tempo: the owner's cut, then miners by incentive and validators by dividends, paid
   as alpha stake.

Null consensus (epoch_consensus = 1) has a single permit holder, the highest-stake UID, whose weights
become incentive directly (every UID equally if it set none); dividends go to every staked UID by
stake, and there is no consensus.

Checked against subtensor's run_epoch.rs and against real mainnet epochs (`simnet replay`,
docs/replay.md).

Not modelled yet: child keys, root, several mechanisms per subnet.
"""

from __future__ import annotations

import math

from .state import RAO, U16_MAX, State, Subnet

OWNER_CUT = 0.18


def normalise(values: list[float]) -> list[float]:
    total = sum(values)
    return [v / total for v in values] if total > 0 else [0.0 for _ in values]


def weighted_median(values: list[float], stake: list[float], kappa: float) -> float:
    """The largest value v such that validators with weight >= v hold more than `kappa` of the stake."""
    pairs = sorted(zip(values, stake), key=lambda p: p[0])
    total = sum(stake)
    if total <= 0:
        return 0.0
    above = total
    result = 0.0
    for value, s in pairs:
        if above / total > kappa:
            result = value
        above -= s
    return result


def to_u16(value: float) -> int:
    return max(0, min(U16_MAX, int(round(value * U16_MAX))))


def run(state: State, subnet: Subnet) -> dict:
    """Run one epoch on `subnet`, write the results into state, and return them."""
    neurons = subnet.neurons
    n = len(neurons)
    if n == 0:
        return {}
    block, h = state.block, subnet.hyper
    owner = subnet.uid_of(subnet.owner_hotkey)
    null = int(h["epoch_consensus"]) == 1
    total_stake = [float(state.hotkey_stake(x.hotkey, subnet.netuid)) for x in neurons]
    # Stake weight below the network's threshold counts as zero, except the owner's.
    stake = [s if s >= state.stake_threshold or i == owner else 0.0 for i, s in enumerate(total_stake)]

    active = [block - x.last_update <= int(h["activity_cutoff"]) for x in neurons]

    # As on chain: the epoch is weighed by the permits held going in; new permits apply from the next.
    # The owner's hotkey always holds one under Yuma. Null has one permit: the highest stake, first UID on ties.
    if null:
        winner = max(range(n), key=lambda i: (total_stake[i], -i)) if any(total_stake) else None
        permitted = new_permits = {winner} if winner is not None else set()
    else:
        order = sorted(range(n), key=lambda i: (-stake[i], i))
        new_permits = {i for i in order[: int(h["max_validators"])] if stake[i] > 0}
        permitted = {i for i, x in enumerate(neurons) if x.validator_permit}
        if owner is not None:
            new_permits.add(owner)
            permitted.add(owner)
    active_stake = normalise([s if a and i in permitted else 0.0 for i, (s, a) in enumerate(zip(stake, active))])

    committed: dict[str, int] = {}  # hotkey -> block of its oldest commit that is still to be revealed
    if h["commit_reveal_weights_enabled"]:
        for c in subnet.timelocked + subnet.hashed:
            if not subnet.expired(c, subnet.epoch_index):
                committed[c.hotkey] = min(c.block, committed.get(c.hotkey, c.block))

    weights = [[0.0] * n for _ in range(n)]
    for i, row in subnet.weights.items():
        if i not in permitted or i >= n:
            continue
        for j, w in row.items():
            # self-weights removed, except the owner's hotkey (the "burn" pattern); weights set before
            # the target registered removed
            if (j < n and (j != i or i == owner) and neurons[i].last_update > neurons[j].registered_at
                    and committed.get(neurons[i].hotkey, block) >= neurons[j].registered_at):
                weights[i][j] = float(w)
        if not null:
            weights[i] = normalise(weights[i])

    if null:
        # The winner's weights are the incentive (all UIDs equally if it set none); every staker gets
        # dividends by stake; there is no consensus and no bonds.
        row = weights[winner] if winner is not None else [0.0] * n
        incentive = normalise(row if any(row) else [1.0] * n)
        dividends = normalise([max(0.0, s) for s in total_stake])
        consensus = [0.0] * n
        clipped = [[0.0] * n for _ in range(n)]
        bonds = [[0.0] * n for _ in range(n)]
    else:
        kappa = int(h["kappa"]) / U16_MAX
        consensus = [weighted_median([weights[i][j] for i in range(n)], active_stake, kappa) for j in range(n)]
        clipped = [[min(weights[i][j], consensus[j]) for j in range(n)] for i in range(n)]
        rank = [sum(active_stake[i] * clipped[i][j] for i in range(n)) for j in range(n)]
        incentive = normalise(rank)

        bonds, dividends = _bonds(subnet, neurons, weights, clipped, consensus, incentive, active_stake)

    trust = [sum(clipped[i]) for i in range(n)]

    emission = int(subnet.extra.get("alpha_emission_per_block", RAO)) * int(h["tempo"]) if subnet.started else 0
    owner_part = int(emission * OWNER_CUT)
    miner_part = (emission - owner_part) // 2
    validator_part = emission - owner_part - miner_part
    paid = [int(miner_part * incentive[i]) + int(validator_part * dividends[i]) for i in range(n)]

    for i, x in enumerate(neurons):
        x.validator_permit = i in new_permits
        x.consensus, x.incentive, x.dividends = to_u16(consensus[i]), to_u16(incentive[i]), to_u16(dividends[i])
        x.validator_trust = to_u16(trust[i]) if i in permitted else 0
        x.rank = x.incentive
        x.trust = x.consensus
        x.emission = paid[i]
        x.pruning_score = to_u16(max(incentive[i], dividends[i]))
        credit(state, subnet.netuid, x.hotkey, x.coldkey, paid[i])
    if owner_part:
        credit(state, subnet.netuid, subnet.owner_hotkey, subnet.owner_coldkey, owner_part)
    if not null and int(h.get("yuma_version", 2)) < 3:
        bonds = col_max_upscale(bonds)  # Yuma 2 stores bonds scaled so each miner's largest is 1
    subnet.bonds = {i: {j: to_u16(b) for j, b in enumerate(row) if b > 0} for i, row in enumerate(bonds) if any(row)}

    return {
        "block": block, "stake": stake, "active": active, "permits": sorted(new_permits), "consensus": consensus,
        "incentive": incentive, "dividends": dividends, "trust": trust, "emission": paid, "owner": owner_part,
    }


def _bonds(subnet, neurons, weights, clipped, consensus, incentive, active_stake):
    """Bonds and dividends, Yuma 2 or Yuma 3 (with or without liquid alpha), as in run_epoch.rs."""
    h, n = subnet.hyper, len(neurons)
    penalty = int(subnet.extra.get("bonds_penalty", U16_MAX)) / U16_MAX
    # Weights for bonds: from raw (penalty 0) to clipped (penalty 1).
    for_bonds = [[w + penalty * (c - w) for w, c in zip(wr, cr)] for wr, cr in zip(weights, clipped)]
    # Bonds on a miner that registered after the previous epoch are dropped.
    cutoff = subnet.last_step + 1
    previous = [[0.0 if cutoff <= neurons[j].registered_at else subnet.bonds.get(i, {}).get(j, 0) / U16_MAX
                 for j in range(n)] for i in range(n)]
    alpha = 1 - int(h["bonds_moving_avg"]) / 1_000_000

    if int(h.get("yuma_version", 2)) < 3:
        delta = col_normalise([[for_bonds[i][j] * active_stake[i] for j in range(n)] for i in range(n)])
        previous = col_normalise(previous)
        bonds = col_normalise([[alpha * delta[i][j] + (1 - alpha) * previous[i][j] for j in range(n)] for i in range(n)])
        return bonds, normalise([sum(bonds[i][j] * incentive[j] for j in range(n)) for i in range(n)])

    # Yuma 3: bonds are each validator's own EMA of its weights, kept as fractions of 1 (not normalised).
    selected = _liquid_alpha_consensus(subnet, neurons, consensus) if h.get("liquid_alpha_enabled") else []
    if any(selected):
        low, high = int(h["alpha_low"]) / U16_MAX, int(h["alpha_high"]) / U16_MAX
        steep = _fixed(h.get("alpha_sigmoid_steepness", 1000))
        bonds = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                w, b = for_bonds[i][j], previous[i][j]
                if w <= 0:
                    continue  # the chain keeps only the bonds this validator still weights
                diff = min(max(w - selected[j], 0.0), 1.0) if w >= b else min(max(b - w, 0.0), 1.0)
                a = low + (high - low) / (1 + math.exp(-steep / 100 * (diff - 0.5)))
                a = min(max(a, low), high)
                bonds[i][j] = min(1.0, (1 - a) * b + a * w)
    else:
        bonds = [[max(0.0, alpha * for_bonds[i][j] + (1 - alpha) * previous[i][j]) for j in range(n)] for i in range(n)]
    share = col_normalise(bonds)
    per_validator = [sum(share[i][j] * incentive[j] for j in range(n)) for i in range(n)]
    return bonds, normalise([per_validator[i] * active_stake[i] for i in range(n)])


def _liquid_alpha_consensus(subnet, neurons, current):
    """The consensus liquid alpha compares against: the previous epoch's, unless the subnet chose current."""
    mode = str(subnet.extra.get("liquid_alpha_consensus_mode", "Auto"))
    previous = mode == "Previous" or (mode == "Auto" and int(subnet.extra.get("bonds_penalty", U16_MAX)) == U16_MAX)
    stored = [x.consensus / U16_MAX for x in neurons]
    return stored if previous and any(stored) else list(current)


def _fixed(value) -> float:
    """An I32F32 hyperparameter as the SDK returns it ({"bits": ...}), or a plain number."""
    return value["bits"] / 2 ** 32 if isinstance(value, dict) else float(value)


def col_max_upscale(matrix: list[list[float]]) -> list[list[float]]:
    n = len(matrix)
    tops = [max((matrix[i][j] for i in range(n)), default=0.0) for j in range(n)]
    return [[matrix[i][j] / tops[j] if tops[j] > 0 else 0.0 for j in range(n)] for i in range(n)]


def col_normalise(matrix: list[list[float]]) -> list[list[float]]:
    n = len(matrix)
    cols = [sum(matrix[i][j] for i in range(n)) for j in range(n)]
    return [[matrix[i][j] / cols[j] if cols[j] > 0 else 0.0 for j in range(n)] for i in range(n)]


def credit(state: State, netuid: int, hotkey: str, owner: str, amount: int) -> None:
    """Pay `amount` alpha to a hotkey's stakers pro rata, or to its owner if nobody stakes on it."""
    if amount <= 0:
        return
    holders = {ck: v for (hk, ck, nu), v in state.stake.items() if hk == hotkey and nu == netuid}
    total = sum(holders.values())
    if total == 0:
        key = (hotkey, owner, netuid)
        state.stake[key] = state.stake.get(key, 0) + amount
        return
    for ck, v in holders.items():
        state.stake[(hotkey, ck, netuid)] += amount * v // total
