# Epoch replay against mainnet

29 real epochs, captured with `tools/capture_epochs.py` and replayed with `simnet replay`. For each
subnet, simnet is given the chain's state one block before the epoch (stake, weights, bonds, permits,
hyperparameters) and runs its own epoch; the table shows the largest difference from what the chain computed,
for any UID, as a fraction of 1 (u16 values divided by 65535).

- Consensus and incentive within 0.002: **29 of 29** subnets.
- Dividends within 0.005 where simnet models them (Yuma 2 without liquid alpha, and Null): **13 of 13**.

| netuid | name | block | UIDs | weight rows | consensus | incentive | dividends | notes |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1 | Apex | 9604308 | 256 | 10 | 0.0007 | 0.0010 | 0.0001 |  |
| 2 | DaniLabs | 9604185 | 256 | 6 | 0.0000 | 0.0000 | 0.5073 | liquid alpha (bonds not modelled); Yuma 3 (bonds not modelled) |
| 3 | Teutonic | 9604184 | 256 | 1 | 0.0000 | 0.0000 | 0.0000 |  |
| 4 | Targon | 9604183 | 256 | 10 | 0.0000 | 0.0000 | 0.0000 |  |
| 5 | Hone | 9604182 | 256 | 11 | 0.0000 | 0.0000 | 0.0002 |  |
| 6 | Numinous | 9604181 | 256 | 10 | 0.0000 | 0.0000 | 0.0003 |  |
| 7 | Tensorader | 9604312 | 169 | 4 | 0.0000 | 0.0000 | 0.5457 | Yuma 3 (bonds not modelled) |
| 8 | Vanta | 9604179 | 256 | 14 | 0.0000 | 0.0000 | 0.0000 |  |
| 9 | iota | 9604178 | 256 | 11 | 0.0000 | 0.0000 | 0.0001 |  |
| 10 | Pareton | 9604177 | 256 | 14 | 0.0000 | 0.0000 | 0.0014 |  |
| 11 | TrajectoryRL | 9604176 | 256 | 7 | 0.0000 | 0.0000 | 0.0000 |  |
| 13 | Data Universe | 9604174 | 256 | 9 | 0.0013 | 0.0009 | 0.0002 |  |
| 14 | Cacheon | 9604173 | 256 | 7 | 0.0000 | 0.0000 | 0.0000 | Yuma 3 (bonds not modelled) |
| 26 | Pocket | 9604271 | 223 | 3 | 0.0000 | 0.0000 | 0.3768 | Yuma 3 (bonds not modelled) |
| 35 | TTedu | 9604286 | 256 | 3 | 0.0000 | 0.0000 | 0.1356 | Yuma 3 (bonds not modelled) |
| 47 | Optia | 9604273 | 217 | 2 | 0.0000 | 0.0000 | 0.2569 | Yuma 3 (bonds not modelled) |
| 57 | Roa | 9604262 | 8 | 0 | 0.0000 | 0.0000 | 0.0000 | Null consensus |
| 58 | Attune | 9604279 | 494 | 1 | 0.0000 | 0.0000 | 0.0000 | Null consensus |
| 59 | agent-arena | 9604352 | 256 | 5 | 0.0000 | 0.0000 | 0.3866 | Yuma 3 (bonds not modelled) |
| 70 | Fugal | 9604353 | 256 | 4 | 0.0000 | 0.0000 | 0.2174 | Yuma 3 (bonds not modelled) |
| 76 | Ormas | 9604248 | 256 | 6 | 0.0000 | 0.0000 | 0.2687 | Yuma 3 (bonds not modelled) |
| 78 | waw | 9604246 | 256 | 2 | 0.0000 | 0.0000 | 0.0035 | Yuma 3 (bonds not modelled) |
| 84 | ansuz | 9604239 | 256 | 4 | 0.0000 | 0.0000 | 0.3846 | Yuma 3 (bonds not modelled) |
| 86 | OnSale | 9604233 | 7 | 3 | 0.0000 | 0.0000 | 0.2212 | Yuma 3 (bonds not modelled) |
| 90 | KubeTEE | 9604260 | 162 | 9 | 0.0000 | 0.0000 | 0.2932 | Yuma 3 (bonds not modelled) |
| 108 | ChipForge | 9604345 | 211 | 6 | 0.0000 | 0.0000 | 0.4403 | Yuma 3 (bonds not modelled) |
| 109 | armeni | 9604217 | 256 | 4 | 0.0000 | 0.0000 | 0.2044 | Yuma 3 (bonds not modelled) |
| 113 | Elo | 9604209 | 256 | 4 | 0.0000 | 0.0000 | 0.1444 | Yuma 3 (bonds not modelled) |
| 116 | Carbon | 9604356 | 512 | 1 | 0.0000 | 0.0000 | 0.0000 | Null consensus |
