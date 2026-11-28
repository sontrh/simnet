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

Early. The seam is proven: unmodified v11 code reads a metagraph and sets weights against a 200-line fake,
and the SDK's own checks run on the fake's state ([`spike/FINDINGS.md`](spike/FINDINGS.md)).
The plan, architecture and roadmap are in [`docs/design.md`](docs/design.md).

## License

Apache-2.0
