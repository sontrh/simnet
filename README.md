# simnet

A simulated Bittensor chain for testing subnet code written against SDK v11: in-process, in milliseconds,
with no node, no Docker and no test TAO.

```python
client = bt.Subtensor(substrate=simnet.Chain())   # unmodified bittensor 11 code from here on
```

Bittensor 11 removed `MockSubtensor` and tells developers to "test against a local node". simnet plugs into
the SDK's own `substrate=` seam, plays the chain behind it, runs Yuma and Null epochs, and lets a team throw
weight copiers, colluding validators and flaky miners at its incentive mechanism before going live.

Built for the 2026 Bittensor Global Hackathon (Developer Tools & Infrastructure).

## Status

Working core, in progress. With bittensor 11.3:

- `examples/lifecycle.py` runs a subnet's whole life through the unmodified SDK: register a subnet,
  start it, register a validator and three miners (through MEV Shield, as the SDK requires), stake,
  serve axons, set weights, run epochs. Miner incentive comes out 0.5 / 0.3 / 0.2, as weighted.
- Refusals carry the chain's own error names (`SettingWeightsTooFast`, `NeuronNoValidatorPermit`, ...).
- The rendered metagraph, hyperparameters and neurons match the keys and types of mainnet's.
- Yuma (consensus, clipping, bonds, dividends) and Null epochs; tests on hand-worked cases.
- Adversarial scenarios and a robustness report (below).
- 41 tests, about 15 seconds, no network.

Next: an epoch replay against mainnet, a differential run against the official localnet image, and
commit-reveal. Plan and architecture: [`docs/design.md`](docs/design.md).

```bash
pip install -e ".[test]"
pytest -q
python examples/lifecycle.py
```

## Adversarial scenarios

A scenario is a TOML file of validator and miner groups. Validators have a stake and a policy that turns
their measurement of the miners into weights; miners have a true quality. Every action goes through the SDK.

```bash
simnet run scenarios/ --report report.md   # exits 1 if any scenario misses its expectations
```

What the shipped scenarios show with simnet's Yuma model ([full report](docs/robustness-report.md)):

| scenario | result |
|---|---|
| `baseline` | incentive ranks miners exactly by quality |
| `colluding-minority` | a third of the stake voting for its own weak miner is clipped: the colluders lose 97% of their dividends and the miner gets only what its quality earns |
| `colluding-majority` | 60% of the stake takes all miner incentive (fails on purpose: kappa = 0.5 is the line) |
| `lazy-validator` | a validator that stops setting weights keeps earning until it goes inactive, then its bonds decay |
| `sybil-miners` | four hotkeys serving one model are each paid by quality, so the operator earns four times |
| `weight-copier` | a validator that copies consensus earns 1% more per stake than honest ones (fails on purpose: commit-reveal is the defence) |

A policy can be your own validator code: `policy = "mypackage.weights:set_weights"`, a function that takes a
`simnet.scenarios.View` (epoch, uid, the SDK client, this epoch's miner scores) and returns `{uid: weight}`.

## License

Apache-2.0
