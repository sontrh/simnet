# When mainnet opens timelocked weights

Every `TimelockedWeightsRevealed` event of mainnet blocks 9,778,730 to 9,778,789 and 9,778,806 to 9,778,979,
against the block of the subnet's last epoch. Made by `tools/reveal_timing.py`, read-only.

| | |
|---|---:|
| Blocks | 234 |
| Commits opened | 440 |
| Subnets | 55 |
| Opened in the epoch block, before the epoch is computed | 140 (32%) |
| Opened after it, so they count one epoch later | **300 (68%)** |
| Validators (one per subnet) always in time / always late / both | 98 / 183 / 5 |

| Blocks after the epoch | Commits |
|---:|---:|
| 0 | 140 |
| 4 | 1 |
| 5 | 66 |
| 6 | 216 |
| 7 | 2 |
| 8 | 4 |
| 9 | 1 |
| more than 10 | 10 |

Why: the SDK encrypts weights to a drand round. It predicts the block of the reveal epoch and aims three blocks
past it, so that the round is on the chain by then (`SECURITY_BLOCK_OFFSET` in the SDK's `bittensor-core`). The
chain opens commits first and computes the epoch second, in the same block, then tries the sealed ones again at
every block. A commit aimed three blocks past the epoch is therefore opened just after the epoch that was meant to
use it. It counts in the next one, a full tempo later: 72 minutes at the default tempo of 360.

simnet reads the round the SDK chose and does the same.
