# What the reveal period does to a weight copier

What a validator that copies the last consensus earns per unit of stake, against its fair share. Mean of
3 seeds, lowest and highest in brackets. `scenarios/weight-copier.toml`: 120 epochs, miner quality drifting
by 0.03 per epoch. Made by `tools/reveal_period.py`.

| commit-reveal | Yuma 2 | Yuma 3 |
|---|---:|---:|
| off | +0.7% (+0.6 to +0.8) | +0.4% (+0.2 to +0.5) |
| 1 epoch | +0.7% (+0.6 to +0.8) | +0.4% (+0.2 to +0.5) |
| 2 epochs | +0.2% (+0.2 to +0.3) | -0.2% (-0.4 to +0.1) |
| 3 epochs | -0.2% (-0.2 to -0.2) | -0.7% (-0.9 to -0.4) |
| 5 epochs | -0.9% (-1.1 to -0.7) | -1.7% (-2.1 to -1.0) |

At a period of one epoch, the chain's default, the numbers are the same as with commit-reveal off: a commit
made in an epoch is opened just before that epoch's results are computed, so it is no older than plain weights,
and the last consensus is public either way. It does hide a validator's weights within the epoch, which this
copier does not look at. Longer periods make the copier's information older than the honest validators'.
