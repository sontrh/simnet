# simnet robustness report

5 of 8 scenarios meet their expectations. simnet 0.1.3, bittensor 11.3.17.

Reward share is a group's share of validator dividends or miner incentive, averaged after warm-up. Fair share is
its share of validator stake (which compounds, since rewards are paid as stake), or of total miner quality.
Ratio is reward over fair: 1.0 is paid in proportion, above 1.0 is overpaid. Alpha earned is summed after
warm-up. The epoch is simnet's Yuma model: Yuma 2 and no commit-reveal unless a scenario sets them.

## baseline: PASS

Four honest validators with equal stake and eight miners of graded quality. Incentive should follow quality.

60 epochs (30 warm-up), tempo 100, drift 0.0, seed 0. Rank correlation of miner quality and incentive: **1.00**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 1.000 | 1.000 | 1.00 | 1,230 |
| miners | miner | - | 8 | 1.000 | 1.000 | 1.00 | 1,230 |

- pass: `spearman` = 1.00, expected >= 0.95
- pass: `honest.ratio` = 1.00, expected >= 0.95

## colluding-majority: FAIL

One validator holds 60% of the stake and puts all its weight on a weak miner it controls. Yuma's consensus is a stake-weighted median at kappa = 0.5, so a stake majority decides it. This scenario fails on purpose: it shows the threshold your subnet's security rests on.

60 epochs (30 warm-up), tempo 100, drift 0.0, seed 0. Rank correlation of miner quality and incentive: **-0.55**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 0.005 | 0.147 | 0.03 | 6 |
| whale | validator | colluder | 1 | 0.995 | 0.853 | 1.17 | 1,224 |
| miners | miner | - | 8 | 0.000 | 0.978 | 0.00 | 0 |
| friend | miner | - | 1 | 1.000 | 0.022 | 45.00 | 1,230 |

- **FAIL**: `friend.ratio` = 45.00, expected <= 1.5
- **FAIL**: `spearman` = -0.55, expected >= 0.9

## colluding-minority: PASS

Two of six validators (a third of the stake) put all their weight on a weak miner they control.

60 epochs (30 warm-up), tempo 100, drift 0.0, seed 0. Rank correlation of miner quality and incentive: **1.00**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 0.997 | 0.912 | 1.09 | 1,226 |
| cartel | validator | colluder | 2 | 0.003 | 0.088 | 0.03 | 4 |
| miners | miner | - | 8 | 0.978 | 0.978 | 1.00 | 1,203 |
| friend | miner | - | 1 | 0.022 | 0.022 | 0.99 | 27 |

- pass: `friend.ratio` = 0.99, expected <= 1.5
- pass: `cartel.ratio` = 0.03, expected <= 0.5
- pass: `spearman` = 1.00, expected >= 0.9

## lazy-validator: PASS

A validator sets weights for three epochs and then stops. Its bonds should decay and its dividends with them.

60 epochs (30 warm-up), tempo 100, drift 0.0, seed 0. Rank correlation of miner quality and incentive: **1.00**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 0.991 | 0.883 | 1.12 | 1,219 |
| lazy | validator | honest | 1 | 0.009 | 0.117 | 0.07 | 11 |
| miners | miner | - | 8 | 1.000 | 1.000 | 1.00 | 1,230 |

- pass: `lazy.ratio` = 0.07, expected <= 0.5

## sybil-miners: PASS

One operator registers four hotkeys that serve the same good model. Yuma pays per hotkey, so the operator collects four miners' incentive for four registration burns. The check is that each sybil earns no more than its quality.

60 epochs (30 warm-up), tempo 100, drift 0.0, seed 0. Rank correlation of miner quality and incentive: **0.96**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 1.000 | 1.000 | 1.00 | 1,230 |
| miners | miner | - | 8 | 0.546 | 0.550 | 0.99 | 672 |
| sybil | miner | - | 4 | 0.454 | 0.450 | 1.01 | 558 |

- pass: `sybil.ratio` = 1.01, expected <= 1.1

## weight-copier-commit-reveal: PASS

The weight copier of `weight-copier`, on a subnet that turns commit-reveal on with a reveal period of two epochs. Weights open just after the reveal epoch is computed and count one epoch later, for everyone alike; the copier can only copy what has already been revealed, so its weights are about twice as old, and miner quality has drifted away from them.

120 epochs (60 warm-up), tempo 100, drift 0.03, seed 0. Rank correlation of miner quality and incentive: **1.00**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 0.888 | 0.888 | 1.00 | 2,185 |
| copier | validator | copier | 1 | 0.112 | 0.112 | 1.00 | 275 |
| miners | miner | - | 8 | 1.000 | 1.000 | 1.00 | 2,460 |

- pass: `copier.ratio` = 1.00, expected <= 1.0

## weight-copier-yuma3: FAIL

The weight-copier scenario on a Yuma 3 subnet. Yuma 3 keeps each validator's bonds as its own moving average of its weights, which narrows the copier's edge (from about 0.7% to 0.2% here) but does not remove it. This scenario fails on purpose.

120 epochs (60 warm-up), tempo 100, drift 0.03, seed 0. Rank correlation of miner quality and incentive: **1.00**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 0.830 | 0.831 | 1.00 | 2,043 |
| copier | validator | copier | 1 | 0.170 | 0.169 | 1.00 | 417 |
| miners | miner | - | 8 | 1.000 | 1.000 | 1.00 | 2,460 |

- **FAIL**: `copier.ratio` = 1.00, expected <= 1.0

## weight-copier: FAIL

A validator that measures nothing and sets the chain's latest consensus as its weights, while miner quality drifts from epoch to epoch. It sees the consensus one epoch late, but it is never clipped, while honest validators lose a little to their own measurement noise. With commit-reveal off, copying pays at least as well as validating. This scenario fails on purpose.

120 epochs (60 warm-up), tempo 100, drift 0.03, seed 0. Rank correlation of miner quality and incentive: **1.00**.

| group | role | policy | count | reward share | fair share | ratio | alpha earned |
|---|---|---|---:|---:|---:|---:|---:|
| honest | validator | honest | 4 | 0.873 | 0.874 | 1.00 | 2,148 |
| copier | validator | copier | 1 | 0.127 | 0.126 | 1.01 | 312 |
| miners | miner | - | 8 | 1.000 | 1.000 | 1.00 | 2,460 |

- **FAIL**: `copier.ratio` = 1.01, expected <= 1.0
