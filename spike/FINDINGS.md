# Seam spike, 2026-11-28: GO

Question: can unmodified bittensor 11.3.7 code run against an in-process fake chain through
`bt.Subtensor(substrate=...)`?

Answer: yes. `spike/seam_spike.py` (about 200 lines) runs, with no change to SDK code:

- `client.block` -> 1000 (from the fake's clock)
- `client.subnets.metagraph(1)` -> 3 neurons, uid 0 with a validator permit
- `client.execute(bt.SetWeights(netuid=1, uids=[0, 1], weights=[0.7, 0.3]), wallet)` -> success. The fake
  receives `Call(module='SubtensorModule', function='set_mechanism_weights',
  params={'netuid': 1, 'mecid': 0, 'dests': [0, 1], 'weights': [65535, 28086], 'version_key': 0})`:
  the SDK has already normalised the weights to u16, so the fake only stores them.
- With `LastUpdate` set to the current block, the SDK's own preflight refused with the chain's message:
  "Weights on netuid 1 were last set 0 blocks ago; the rate limit is 100 blocks. Retry in ~100 blocks
  (~1200s)." The simulator's state drives the SDK's real checks.

What the SDK asked of the fake, in order:

| SDK use | Substrate calls |
|---|---|
| connect | `connect`, `query_map SubtensorModule.TokenSymbol` (display symbols; a `ChainError` here is tolerated) |
| `block` | `block_number` |
| `read("metagraph")` | `runtime_call SubnetInfoRuntimeApi.get_metagraph [netuid]` -> plain dict, 75 fields |
| `subnets.metagraph()` | the above plus `query_map Commitments.CommitmentOf / RevealedCommitments [netuid]` |
| `SetWeights` preflight | `block_hash`, `query SubtensorModule.{Uids, CommitRevealWeightsEnabled, WeightsSetRateLimit, LastUpdate, MinAllowedWeights, MaxWeightsLimit, SubnetEpochConsensus, MechanismCountCurrent, SubnetworkN}`, `block_time` |
| `SetWeights` submit | `compose` (identity is fine), `estimate_fee` (optional: a missing one is tolerated), `submit(call, keypair)` -> `ExtrinsicResult` |

Design consequences:

- Reads are plain decoded Python values (no SCALE), so the simulator is a state machine that renders
  storage items and runtime-API dicts. `fixtures/mainnet-sn1-shapes.json` holds the real 75-field
  metagraph shape captured from mainnet; a contract test should diff our output's keys and types
  against a fresh capture.
- Writes arrive as `Call(module, function, params)`: dispatch on `(module, function)`.
- `NotSimulated` must subclass `bittensor.result.ChainError`, so SDK paths that tolerate chain
  errors behave as they would on a real chain, and unsupported features fail loudly with a name.
- Use a non-routable network label (`ws://simnet.invalid:9944`): with `network="local"` the client
  caches token symbols on disk under that name.
- Risk that remains: `Substrate` is imported from a private module (`bittensor._substrate`), though
  the `Client` docstring documents the seam ("e.g. an in-memory fake for tests"). Pin
  `bittensor>=11.3,<12` and run a nightly job against the newest release.
