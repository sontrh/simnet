# simnet: design

A simulated Bittensor chain for testing subnet code written against SDK v11, in-process, in milliseconds,
with no node, no Docker and no test TAO.

Track: **Bittensor Developer Tools & Infrastructure**. Status, 2026-12-22: the integration seam is proven
(see [Bittensor integration](#bittensor-integration)) and the core simulator runs a whole subnet lifecycle
through the unmodified SDK, with adversarial scenarios, a CLI and a [robustness report](robustness-report.md),
and its epoch matches 107 real mainnet epochs to the chain's rounding ([replay](replay.md)). A
[differential run](differential.md) against the official localnet image matches call by call. Commit-reveal is
modelled, and measured against a weight copier ([reveal period](reveal-period.md)).

## Contents

- [The problem](#the-problem)
- [Proposed solution](#proposed-solution)
- [Technical architecture](#technical-architecture)
- [Bittensor integration](#bittensor-integration)
- [What simnet will not do](#what-simnet-will-not-do)
- [Roadmap](#roadmap)
- [Risks](#risks)

## The problem

Bittensor 11 (July 2026) rebuilt the SDK around a small client with typed reads and intents. Its
[migration guide](https://bittensor.com/docs/migration) lists what went with the old API, including
`Subtensor(..., mock=True)` and `MockSubtensor`: "gone - test against a local node". The official subnet
template is archived.

That leaves a subnet team three ways to test validator and miner code against chain behaviour:

| Option | Cost |
|---|---|
| Public testnet | Test TAO is requested by hand on Discord; ~1 request per second per IP on public endpoints; one 12 s block per step; shared, and it stalls (an October epoch-scheduler stall stopped about 414 of 589 testnet subnets). |
| Local node (`subtensor-localnet` image) | Docker, about 1 GB of RAM or more, seconds to minutes per scenario, fast blocks that compress anything measured in blocks 48 times. Fine for integration tests, heavy for unit tests and a CI matrix. |
| Hand-written mocks | Every team writes its own, and they drift from what the SDK actually asks of the chain. |

There is also no current tool to check an incentive mechanism before going live. The public Yuma
simulators predate v11, do not know the Null consensus mode, and are not connected to a subnet's own
validator code. Track 1 of this hackathon gives 30% of its score to robustness "against gaming,
collusion, and adversarial behavior"; teams have nothing to measure that with except a live subnet.

Adoption shows the gap: of 15 well-known subnet repositories checked on 2026-11-28, 13 still pin
bittensor 9 or 10, four months after v11 shipped.

## Proposed solution

`simnet` is a pip-installable package (`pip install bittensor-simnet`, `import simnet`) with four parts:

1. **A simulated chain behind the SDK's own seam.** `bt.Subtensor(substrate=simnet.Chain())` gives a
   client whose reads and intents are served from an in-memory state machine. The code under test is
   unmodified v11 code: `client.subnets.metagraph(netuid)`, `client.execute(bt.SetWeights(...))`.
   The SDK keeps doing its own work (weight normalisation, preflight checks, error messages); simnet
   only plays the chain.
2. **An epoch engine.** Yuma consensus and Null consensus, run every `tempo` blocks over the simulated
   weights and stake, producing consensus, incentive, dividends, bonds and emission per UID.
3. **Scenarios with adversaries.** Scripted participants that act through the same SDK: a weight copier,
   a group of colluding validators, a lazy validator, sybil miners, a dominant-stake validator, miners
   that time out or answer garbage.
4. **A pytest plugin, a CLI and a report.** A `simnet` fixture for unit tests; `simnet run scenario.toml`
   for whole-subnet runs; a Markdown/HTML "incentive robustness report" that a team can attach to a
   submission or a pull request.

A test will look like this (planned API):

```python
import bittensor as bt

def test_validator_sets_weights(simnet):
    subnet = simnet.subnet(validators=1, miners=3)
    client = bt.Subtensor(substrate=simnet)
    my_validator_step(client, subnet.validators[0])      # the team's own code
    assert simnet.weights(subnet.netuid, uid=0) == {1: 0.5, 2: 0.3, 3: 0.2}
    simnet.advance_epoch()
    assert simnet.incentive(subnet.netuid, uid=1) > 0
```

## Technical architecture

```
 team's code ── bittensor 11 (unmodified) ── Client(substrate=…) ──► simnet.Chain
                                                                       │
          reads: query / query_map / runtime_call ◄── render ──── State (accounts, subnets,
          writes: Call(module, function, params) ──► dispatch ──►        neurons, weights,
                                                                          commits, clock)
                                                                       │
                                     clock.advance() ──► every tempo ──► Epoch engine
                                                                          (Yuma | Null)
```

- **`Chain`** implements the SDK's `Substrate` protocol. Reads are served by renderers that turn state
  into the plain decoded values the SDK expects (storage items such as `SubtensorModule.Uids`, and
  runtime-API results such as `SubnetInfoRuntimeApi.get_metagraph`). Writes arrive as
  `Call(module, function, params)` and are dispatched to handlers that check the same conditions the
  chain checks, change state, and return an `ExtrinsicResult` with chain-style errors.
- **`State`** is plain Python data: accounts and balances, subnets with hyperparameters, neurons (UID,
  hotkey, coldkey, stake, axon, registration block), weights and pending commits, and a block clock.
  It can be snapshotted and restored, so a scenario can branch.
- **First scope**, chosen from what subnet code actually uses:
  - intents: transfer, register a subnet, start call, burned registration, serve axon, set weights
    (plain and commit-reveal), add and remove stake, set hyperparameters as owner;
  - reads: metagraph, neurons, hyperparameters, weights, balances, stake, commitments, block and epoch
    status.
  Anything else raises `simnet.NotSimulated`, a subclass of the SDK's `ChainError`, naming the storage
  item or call. Nothing is guessed.
- **Epoch engine.** A Python port of the epoch functions in subtensor's `pallets/subtensor` (Apache-2.0):
  Yuma with stake-weighted median consensus clipped by `kappa`, bonds with their moving average, and
  validator dividends (Yuma 2 and 3, liquid alpha); Null with its single permit holder.
- **Fidelity is measured, not asserted:**
  - *Shape contract.* The keys and types of every rendered runtime-API result are compared with
    captures from mainnet (the first, a 75-field metagraph, is in `spike/fixtures/`).
  - *Epoch replay.* Read one real subnet's weights, stake and bonds at a block, run the engine, compare
    incentive and dividends with what the chain wrote at the next epoch, and publish the error.
  - *Differential run.* The same scripted subnet runs against simnet and against the official
    localnet image in GitHub Actions; call outcomes are diffed and the node's epoch is replayed through
    simnet on every push. (Done: 59 of 59 outcomes match.)
- **Packaging:** Python 3.10+, `bittensor>=11.3.11,<12`, pytest, no other runtime dependencies. Runs on
  ARM64 (it is developed on an Orange Pi 5).

## Bittensor integration

- The integration point is the SDK's documented seam. `bittensor.Client.__init__`: "`substrate` swaps
  the chain-access backend: any `Substrate` implementation (e.g. an in-memory fake for tests)."
- **Spike result, 2026-11-28** ([`spike/FINDINGS.md`](../spike/FINDINGS.md)). With bittensor 11.3.7
  and a 200-line fake:
  - `client.block` and `client.subnets.metagraph(1)` were served from the fake;
  - `client.execute(bt.SetWeights(netuid=1, uids=[0, 1], weights=[0.7, 0.3]), wallet)` reached the fake
    as `set_mechanism_weights` with u16 weights `[65535, 28086]`;
  - with the last update set to the current block, the SDK's own preflight refused with the chain's
    message: "Weights on netuid 1 were last set 0 blocks ago; the rate limit is 100 blocks."
- Mainnet and testnet are used read-only for fixtures and the epoch replay. No key, test TAO or
  registration is needed to use simnet.
- simnet complements networking kits such as TaoWire: they carry requests between miners and
  validators; simnet plays the chain both of them talk to.

## What simnet will not do

- It is not a node and does not execute the real runtime; it models the parts of the chain that
  subnet code depends on, and says so when asked for anything else.
- It does not simulate the AMM or alpha prices beyond what emission and stake need, nor EVM, proxies,
  multisig, crowdloans or governance.
- It does not replace a final test on testnet or a local node; it makes those the last step instead of
  every step.

## Roadmap

| Dates (2026-27) | Milestone |
|---|---|
| 28 Nov - 5 Dec | Seam spike (done); design; package skeleton; CI. **Checkpoint 1.** |
| 6 - 12 Dec | State machine: accounts, subnets, registration, stake, clock, rate limits, commit-reveal; shape contract tests. |
| 13 - 21 Dec | Yuma and Null epoch engine; mainnet epoch replay; pytest plugin; first docs; draft video. **Checkpoint 2.** |
| 22 - 28 Dec | Adversary scenarios, robustness report, CLI, an example subnet tested with simnet. |
| 29 Dec - 4 Jan | Differential CI against localnet; docs site; PyPI release; GitHub Action. |
| 5 - 12 Jan | Final video and write-up; submission. |

## Risks

| Risk | Plan |
|---|---|
| `Substrate` is defined in a private module and the SDK releases often. | Pin `bittensor>=11.3.11,<12`; a nightly job runs the suite against the newest release; the shape contract tests report drift by name. (It happened on 2026-12-11: registration moved to `register_limit` and Shield keys gained an expiry. simnet follows both.) |
| The engine does not match the chain exactly (bond rounding, liquid alpha). | Publish the measured replay error. (Done: within two u16 steps on 107 mainnet epochs, liquid alpha included.) |
| Scope creep. | One subnet lifecycle and one validator loop, done well, before anything else. Unsupported calls fail with `NotSimulated`. |
