"""The epoch: how a subnet turns weights and stake into consensus, incentive, dividends and emission.

A port of the Yuma epoch in subtensor's pallets/subtensor (run_epoch.rs), in plain Python over at most
a few hundred UIDs. Steps, in the chain's order:

1. Active stake: stake of neurons that set weights within `activity_cutoff`, normalised.
2. Validator permits: the `max_validators` highest-stake neurons.
3. Weights: rows of permitted validators, self-weights removed, weights set before the miner
   registered removed, rows normalised.
4. Consensus per miner: the stake-weighted median (kappa) of the validators' weights.
5. Clipped weights: each weight capped at its miner's consensus. Validator trust is the clipped row sum.
6. Rank = stake-weighted clipped weights per miner; incentive is rank normalised.
7. Bonds: clipped weights times stake, column-normalised, then an exponential moving average with the
   previous bonds (alpha = 1 - bonds_moving_avg / 1e6), column-normalised again.
8. Dividends: each validator's bonds times incentive, normalised.
9. Emission for the tempo: the owner's cut, then miners by incentive and validators by dividends, paid
   as alpha stake.

Null consensus (epoch_consensus = 1) has a single permit holder, the highest-stake UID, whose weights
become incentive directly and who receives all validator dividends.

Not modelled yet: liquid alpha, Yuma 3 bond changes, commit-reveal delays, child keys, root.
"""

from __future__ import annotations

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
    stake = [float(state.hotkey_stake(x.hotkey, subnet.netuid)) for x in neurons]

    active = [block - x.last_update <= int(h["activity_cutoff"]) for x in neurons]
    active_stake = normalise([s if a else 0.0 for s, a in zip(stake, active)])

    order = sorted(range(n), key=lambda i: (-stake[i], i))
    if int(h["epoch_consensus"]) == 1:
        permitted = {order[0]} if stake[order[0]] > 0 else set()
    else:
        permitted = {i for i in order[: int(h["max_validators"])] if stake[i] > 0}
    for i, x in enumerate(neurons):
        x.validator_permit = i in permitted

    weights = [[0.0] * n for _ in range(n)]
    for i, row in subnet.weights.items():
        if i not in permitted or i >= n:
            continue
        for j, w in row.items():
            if j < n and j != i and neurons[i].last_update > neurons[j].registered_at:
                weights[i][j] = float(w)
        weights[i] = normalise(weights[i])

    permit_stake = normalise([active_stake[i] if i in permitted else 0.0 for i in range(n)])

    if int(h["epoch_consensus"]) == 1:
        holder = next(iter(permitted), None)
        incentive = weights[holder][:] if holder is not None else [0.0] * n
        consensus = incentive[:]
        clipped = weights
        dividends = [1.0 if i == holder else 0.0 for i in range(n)]
        bonds = [[0.0] * n for _ in range(n)]
    else:
        kappa = int(h["kappa"]) / U16_MAX
        consensus = [weighted_median([weights[i][j] for i in range(n)], permit_stake, kappa) for j in range(n)]
        clipped = [[min(weights[i][j], consensus[j]) for j in range(n)] for i in range(n)]
        rank = [sum(permit_stake[i] * clipped[i][j] for i in range(n)) for j in range(n)]
        incentive = normalise(rank)

        delta = [[clipped[i][j] * permit_stake[i] for j in range(n)] for i in range(n)]
        delta = col_normalise(delta)
        previous = [[subnet.bonds.get(i, {}).get(j, 0) / U16_MAX for j in range(n)] for i in range(n)]
        alpha = 1 - int(h["bonds_moving_avg"]) / 1_000_000
        bonds = col_normalise([[alpha * delta[i][j] + (1 - alpha) * previous[i][j] for j in range(n)] for i in range(n)])
        dividends = normalise([sum(bonds[i][j] * incentive[j] for j in range(n)) for i in range(n)])

    trust = [sum(clipped[i]) for i in range(n)]

    emission = int(subnet.extra.get("alpha_emission_per_block", RAO)) * int(h["tempo"]) if subnet.started else 0
    owner_part = int(emission * OWNER_CUT)
    miner_part = (emission - owner_part) // 2
    validator_part = emission - owner_part - miner_part
    paid = [int(miner_part * incentive[i]) + int(validator_part * dividends[i]) for i in range(n)]

    for i, x in enumerate(neurons):
        x.consensus, x.incentive, x.dividends = to_u16(consensus[i]), to_u16(incentive[i]), to_u16(dividends[i])
        x.validator_trust = to_u16(trust[i]) if i in permitted else 0
        x.rank = x.incentive
        x.trust = x.consensus
        x.emission = paid[i]
        x.pruning_score = to_u16(max(incentive[i], dividends[i]))
        credit(state, subnet.netuid, x.hotkey, x.coldkey, paid[i])
    if owner_part:
        credit(state, subnet.netuid, subnet.owner_hotkey, subnet.owner_coldkey, owner_part)
    subnet.bonds = {i: {j: to_u16(b) for j, b in enumerate(row) if b > 0} for i, row in enumerate(bonds) if any(row)}

    return {
        "block": block, "stake": stake, "active": active, "permits": sorted(permitted), "consensus": consensus,
        "incentive": incentive, "dividends": dividends, "trust": trust, "emission": paid, "owner": owner_part,
    }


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
