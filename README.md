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
**Demo video (2:39): https://youtu.be/qxz8gnk4KXs** · Docs: https://sontrh.github.io/simnet/

## Status

Working core, in progress. With bittensor 11.3:

- `examples/lifecycle.py` runs a subnet's whole life through the unmodified SDK: register a subnet,
  start it, register a validator and three miners (through MEV Shield, as the SDK requires), stake,
  serve axons, set weights, run epochs. Miner incentive comes out 0.5 / 0.3 / 0.2, as weighted.
- Refusals carry the chain's own error names (`SettingWeightsTooFast`, `NeuronNoValidatorPermit`, ...).
- The rendered metagraph, hyperparameters and neurons match the keys and types of mainnet's.
- Yuma 2, Yuma 3 (with or without liquid alpha) and Null epochs, matching real mainnet epochs to the
  chain's own rounding (below).
- Adversarial scenarios and a robustness report (below).
- 155 tests (107 of them mainnet replays), about 12 seconds, no network.

Next: a differential run against the official localnet image, commit-reveal delays, and a PyPI release.

## Replay against mainnet

`tools/capture_epochs.py` records a subnet's state one block before a real epoch and what the chain
computed in it; `simnet replay` runs simnet's epoch on the same state. On **107 mainnet subnets**
(73 Yuma 2, 24 Yuma 3, 5 Yuma 3 with liquid alpha, 5 Null; [table](docs/replay.md)), consensus, incentive
and dividends all match the chain within two u16 steps (0.00003), that is, to the chain's own rounding.

The replay found three rules simnet had wrong, now fixed and tested: the subnet owner's hotkey may weight
itself (the "burn" pattern) and always holds a validator permit, an epoch is weighed by the permits held
going in, and under Null consensus every staker earns dividends by stake. A wider capture then showed that
commit-reveal subnets reveal weights in the epoch block itself, before the epoch runs.

```bash
python tools/capture_epochs.py --count 10    # needs network; public nodes keep ~256 blocks of state
simnet replay tests/fixtures/epochs --report replay.md
```

Plan and architecture: [`docs/design.md`](docs/design.md).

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
| `weight-copier` | a validator that copies consensus earns 0.7% more per stake than honest ones (fails on purpose: commit-reveal is the defence) |
| `weight-copier-yuma3` | the same on Yuma 3: the copier's edge narrows to 0.2% but does not go away (fails on purpose) |

A policy can be your own validator code: `policy = "mypackage.weights:set_weights"`, a function that takes a
`simnet.scenarios.View` (epoch, uid, the SDK client, this epoch's miner scores) and returns `{uid: weight}`.

## License

Apache-2.0
