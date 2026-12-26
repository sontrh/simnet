---
title: simnet
---

<img src="logo.png" alt="simnet logo: a terminal prompt above the name simnet" width="140">

# simnet

A simulated Bittensor chain for testing subnet code written against SDK v11: in-process, in seconds,
with no node, no Docker and no test TAO.

**[Try it in your browser](try/)** · [Demo video (3:22)](https://youtu.be/seG5wbbsNy0) · [Code on GitHub](https://github.com/sontrh/simnet)

```python
import bittensor as bt, simnet

chain = simnet.Chain()
client = bt.Subtensor(network=simnet.NETWORK,
                      substrate=chain)
# unmodified bittensor 11 code from here on
subnet = simnet.build_subnet(chain, client,
                             validators=2, miners=3)
```

Bittensor 11 removed `MockSubtensor` and tells developers to test against a local node. simnet plugs into
the SDK's own `substrate=` seam and plays the chain behind it: subnet registration, MEV-shielded neuron
registration, staking, axons, weights, and the Yuma and Null epochs, with the chain's own error names.

## What you can do with it

- **Unit-test validator and miner code** with the pytest fixtures `simnet_chain` and `simnet_client`.
- **Attack your incentive mechanism** before going live: `simnet run scenarios/` pits honest validators
  against weight copiers, colluding validators, a stake majority, lazy validators and sybil miners, with
  your own weight-setting code as a policy. See the [robustness report](robustness-report.md).
- **Choose a reveal period with numbers**: how long weights must stay sealed before copying them stops
  paying. One epoch, the chain's default, takes most of the copier's edge; two take all of it. See the
  [reveal period table](reveal-period.md), and [when mainnet really opens weights](reveal-timing.md).
- **Trust the numbers**: simnet's epoch is replayed against real mainnet epochs. Consensus, incentive and
  dividends match the chain to its own rounding on 107 of 107 subnets (Yuma 2, Yuma 3, liquid alpha,
  Null); see the [replay](replay.md). And on every push, a scripted subnet runs on simnet and on the
  official localnet image side by side, call by call; see the [differential run](differential.md).

## Start

```bash
pip install bittensor-simnet
```

Or, with the example, the scenarios and the tests:

```bash
git clone https://github.com/sontrh/simnet && cd simnet
pip install -e ".[test]"
pytest -q
python examples/lifecycle.py
simnet run scenarios/ --report report.md
```

## More

- [Design](design.md): problem, architecture, Bittensor integration, roadmap, risks
- [Robustness report](robustness-report.md), [reveal period](reveal-period.md), [mainnet replay](replay.md) and [differential run](differential.md)
- [Who it is for, and how it reaches them](go-to-market.md)
- [Source on GitHub](https://github.com/sontrh/simnet) (Apache-2.0)

Built for the 2026 Bittensor Global Hackathon, Developer Tools & Infrastructure track.
