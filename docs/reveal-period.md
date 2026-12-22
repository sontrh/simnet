# What the reveal period does to a weight copier

What a validator that copies the last consensus earns per unit of stake, against its fair share. Mean of
3 seeds, lowest and highest in brackets. `scenarios/weight-copier.toml`: 120 epochs, miner quality drifting
by 0.03 per epoch. Made by `tools/reveal_period.py`.

| commit-reveal | Yuma 2 | Yuma 3 |
|---|---:|---:|
| off | +0.7% (+0.6 to +0.8) | +0.4% (+0.2 to +0.5) |
| 1 epoch | +0.2% (+0.2 to +0.3) | -0.2% (-0.4 to +0.1) |
| 2 epochs | -0.2% (-0.2 to -0.2) | -0.7% (-0.9 to -0.4) |
| 3 epochs | -0.6% (-0.7 to -0.4) | -1.2% (-1.5 to -0.7) |
| 5 epochs | -1.2% (-1.4 to -1.0) | -2.1% (-2.4 to -1.3) |

Even at the chain's default of one epoch the copier loses most of its edge. The SDK times a commit to open a few
blocks after the reveal epoch is computed ([measured on mainnet](reveal-timing.md)), so weights count one epoch
later than the period says. What the copier copies is then older than what the honest validators measured. From
two epochs on, copying pays less than honest work on both versions of Yuma.
