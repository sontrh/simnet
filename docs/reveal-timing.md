# When mainnet opens timelocked weights

Every `TimelockedWeightsRevealed` event of mainnet blocks 9,778,730 to 9,778,789 and 9,778,806 to 9,778,979,
against the block of the subnet's last epoch. Made by `tools/reveal_timing.py`, read-only.

| | |
|---|---:|
| Blocks | 234 |
| Commits opened | 440 |
| Subnets | 55 |
| Opened in the epoch block, before the epoch is computed | 140 (32%) |
| Opened after it, so they count one tempo later | **300 (68%)** |
| Validators (one per subnet): always in that block / always after it / both | 98 / 183 / 5 |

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

Why: the SDK encrypts weights to a drand round. It predicts the block at which the reveal epoch starts and aims
three blocks past it (`SECURITY_BLOCK_OFFSET` in the SDK's `bittensor-core`). In that starting block the chain first
opens the commits whose round it has, then computes the epoch; after it, it tries the sealed ones at every block. So
weights aimed three blocks past are opened just after a computation and count in the next one, a full tempo later: 72
minutes at the default tempo of 360. A commit whose round is out earlier is opened in the block itself, and counts there.

The offset is deliberate: it has been in the SDK's code since August 2025. Before configurable tempos (subtensor pull
request 2638, June 2026) an epoch was computed in its last block, so weights opened at its start were used at its end.
Now it is computed in its first block. The wait is the same as it was; the two ways to be opened are now one
computation apart.

simnet reads the round the SDK chose and does the same.
