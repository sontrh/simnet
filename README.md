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
- 27 tests, about 3 seconds, no network.

Next: adversary scenarios, a robustness report and CLI, an epoch replay against mainnet, and a
differential run against the official localnet image. Plan and architecture: [`docs/design.md`](docs/design.md).

```bash
pip install -e ".[test]"
pytest -q
python examples/lifecycle.py
```

## License

Apache-2.0
