<p align="center">
  <img src="docs/logo.png" alt="simnet logo: a small chain of blocks inside a laboratory flask" width="180">
</p>

<h1 align="center">simnet</h1>

<p align="center"><strong>A Bittensor chain in a flask: test your subnet before mainnet does.</strong></p>

<p align="center">
  <a href="https://github.com/sontrh/simnet/actions/workflows/ci.yml"><img src="https://github.com/sontrh/simnet/actions/workflows/ci.yml/badge.svg" alt="ci"></a>
  <a href="https://github.com/sontrh/simnet/actions/workflows/differential.yml"><img src="https://github.com/sontrh/simnet/actions/workflows/differential.yml/badge.svg" alt="differential"></a>
</p>

Bittensor 11 removed `MockSubtensor` and tells developers to test against a local node. simnet is a simulated chain that plugs into the SDK's own `substrate=` seam instead: unmodified validator and miner code runs against it in-process, with no node, no Docker and no test TAO.

An entry for the [2026 Bittensor Global Hackathon](https://www.hackquest.io/hackathons/2026-Bittensor-Global-Hackathon), Developer Tools & Infrastructure track.

| | |
|---|---|
| Works with | bittensor 11.3.11 and newer 11.x, Python 3.10 to 3.13. A nightly job tests the newest SDK release. |
| Status | Working: a subnet's whole life, Yuma 2, Yuma 3 and Null epochs, adversarial scenarios. Not modelled yet: see [Limits](#limits). |
| Checked against the chain | [107 real mainnet epochs](docs/replay.md) replayed to the chain's own rounding, and [45 calls](docs/differential.md) with the same outcome on the official localnet node |
| Docs | [sontrh.github.io/simnet](https://sontrh.github.io/simnet/) · [design notes](docs/design.md) |
| Demo video | [youtu.be/qxz8gnk4KXs](https://youtu.be/qxz8gnk4KXs) (2:39) |

## Contents

- [The problem](#the-problem)
- [How it works](#how-it-works)
- [Test your own code](#test-your-own-code)
- [Attack your incentive mechanism](#attack-your-incentive-mechanism)
- [How close it is to the real chain](#how-close-it-is-to-the-real-chain)
- [Try it](#try-it)
- [Tests](#tests)
- [Limits](#limits)
- [Layout](#layout)
- [License](#license)

## The problem

A subnet team that wants to know whether its validator and miner code works has three choices:

| Option | What it costs |
|---|---|
| Public testnet | Test TAO requested by hand, rate-limited endpoints, and 12 seconds for every block |
| Local node | Docker, a gigabyte of memory or more, and seconds to minutes per scenario |
| Hand-written mocks | Each team writes its own, and they drift from what the SDK really asks of the chain |

None of them answers the other question a team has before going live: what happens when a validator copies weights, a third of the stake colludes, or one miner registers four times?

simnet is one place for both: a chain fast enough for unit tests, and scripted adversaries to throw at it.

## How it works

```
your code --> bittensor 11 (unmodified) --substrate=--> simnet.Chain
                                                          |-- reads:  metagraph, hyperparameters, stakes, balances
                                                          |-- writes: the chain's checks, the chain's error names
                                                          '-- clock:  advance(n) runs each epoch when it is due
```

The SDK keeps doing its own work: building calls, preflight checks, weight normalisation, encrypting for MEV Shield. simnet only plays the chain behind it. A call it does not model raises `simnet.NotSimulated` and names what is missing; nothing is guessed.

### What it models

| Area | Calls |
|---|---|
| Subnets | register a subnet, start it, set its hyperparameters as owner or root |
| Neurons | register at the current price or up to a limit, through MEV Shield as the SDK requires; pruning on a full subnet; serve an axon |
| Stake and balances | transfer, add stake, remove stake |
| Weights | set weights, with the version, rate limit, permit and length checks |
| Epochs | Yuma 2, Yuma 3, liquid alpha, Null; consensus, incentive, dividends, bonds, validator permits |

Rules worth knowing:

- **Time moves only when you say so.** `chain.advance(blocks)` and `chain.advance_epoch(netuid)` move the clock; each submitted call also takes one block.
- **A refusal carries the chain's name for it**, such as `SettingWeightsTooFast` or `NeuronNoValidatorPermit`, so code that handles errors can be tested too.
- **State can branch.** Snapshot a chain, try something, and go back.

## Test your own code

Installing simnet adds two pytest fixtures: `simnet_chain`, a fresh chain for each test, and `simnet_client`, a `bt.Subtensor` connected to it.

```python
import bittensor as bt
import simnet

def test_incentive_follows_weights(simnet_chain, simnet_client):
    subnet = simnet.build_subnet(simnet_chain, simnet_client, validators=1, miners=3)
    validator = subnet.validators[0]
    uids = [subnet.uid(simnet_chain, m) for m in subnet.miners]
    simnet_chain.advance(100)  # past the weights rate limit

    # call your own validator here; this line stands in for it
    simnet_client.execute(bt.SetWeights(netuid=subnet.netuid, uids=uids, weights=[0.5, 0.3, 0.2]), validator)

    simnet_chain.advance_epoch(subnet.netuid)
    metagraph = simnet_client.subnets.metagraph(subnet.netuid)
    assert [round(float(metagraph.neuron(u).incentive), 3) for u in uids] == [0.5, 0.3, 0.2]
```

Outside pytest, connect a client yourself:

```python
chain = simnet.Chain()
client = bt.Subtensor(network=simnet.NETWORK, substrate=chain)
```

## Attack your incentive mechanism

A scenario is a TOML file of validator and miner groups. Validators have a stake and a policy that turns their measurement of the miners into weights; miners have a true quality. Every action goes through the SDK.

```sh
simnet run scenarios/ --report report.md   # exits 1 if any scenario misses its expectations
```

What the shipped scenarios show ([full report](docs/robustness-report.md)):

| Scenario | Result |
|---|---|
| `baseline` | Incentive ranks miners exactly by quality. |
| `colluding-minority` | A third of the stake voting for its own weak miner is clipped: the colluders lose 97% of their dividends, and the miner gets only what its quality earns. |
| `colluding-majority` | 60% of the stake takes all miner incentive. **Fails on purpose**: `kappa` = 0.5 is the line. |
| `lazy-validator` | A validator that stops setting weights keeps earning until it goes inactive, then its bonds decay. |
| `sybil-miners` | Four hotkeys serving one model are each paid by quality, so the operator earns four times. |
| `weight-copier` | A validator that copies consensus earns 0.7% more per stake than honest ones. **Fails on purpose**: commit-reveal is the defence. |
| `weight-copier-yuma3` | The same on Yuma 3: the copier's edge narrows to 0.2% but does not go away. **Fails on purpose.** |

**A policy can be your own validator code.** Write `policy = "mypackage.weights:set_weights"`: a function that takes a `simnet.scenarios.View` (epoch, uid, the SDK client, this epoch's miner scores) and returns `{uid: weight}`.

## How close it is to the real chain

A simulator is worth as much as its distance from the real thing, so that distance is measured, in two ways.

**Real epochs, replayed.** `tools/capture_epochs.py` records a mainnet subnet's state one block before an epoch and what the chain computed in it. `simnet replay` runs simnet's epoch on the same state.

| | |
|---|---|
| Subnets | 107: 73 on Yuma 2, 24 on Yuma 3, 5 on Yuma 3 with liquid alpha, 5 on Null |
| Compared | consensus, incentive and dividends of every neuron |
| Largest error | two u16 steps (0.00003), which is the chain's own rounding |

**The same script on a real node.** `tools/differential.py` runs one scripted subnet on simnet and on the official localnet image (`ghcr.io/raofoundation/subtensor-localnet:v497`): 45 calls, 16 of which must be refused (wrong origin, too early, out of bounds, already done). CI repeats it on every push. All 45 outcomes match, and the node's last epoch replays to within one u16 step ([report](docs/differential.md)).

Both found real mistakes, now fixed and tested. Among them:

- a subnet owner's hotkey may weight itself, and always holds a validator permit;
- under Null consensus every staker earns dividends by stake;
- commit-reveal subnets reveal their weights in the epoch block itself, before the epoch runs;
- every new subnet starts on Yuma 3;
- a start call from someone who is not the owner is `BadOrigin`, and an early one `StartCallNotReady`.

## Try it

Needs git and Python 3.10 or newer.

```sh
git clone https://github.com/sontrh/simnet && cd simnet
pip install -e ".[test]"
python examples/lifecycle.py   # a subnet's whole life, printed step by step
simnet run scenarios/          # the adversaries
pytest -q                      # the tests
```

To repeat the measurements above:

```sh
simnet replay tests/fixtures/epochs --report replay.md   # the captured epochs, offline
python tools/capture_epochs.py --count 10                # capture new ones from mainnet, read-only

docker run -d -p 9944:9944 ghcr.io/raofoundation/subtensor-localnet:v497
python tools/differential.py ws://127.0.0.1:9944 --report differential.md
```

## Tests

- **Unit and replay** (`pytest`): 158 tests, 107 of them mainnet epochs. No network; about 20 seconds on an Orange Pi 5.
- **Shapes**: the keys and types of the rendered metagraph, neurons and hyperparameters are compared with captures from mainnet.
- **Scenarios**: CI runs all seven, and requires the four that should pass to pass.
- **Differential**: the run against a real node, on every push and once a week.
- **Nightly**: the suite against the newest bittensor release, because the seam belongs to the SDK and can move. It did in December 2026: registration changed to `register_limit` and Shield keys gained an expiry. simnet follows both.

## Limits

- **No commit-reveal yet.** New subnets on the chain start with it on; simnet starts them with it off.
- **No stake pool pricing.** One TAO stakes as one alpha, so stake values differ from the chain's while the pattern of who is paid does not.
- **Registration price is fixed.** It does not rise and fall with demand.
- **No child keys, root network, sub-mechanisms, EVM, proxies or multisig.** Asking for them raises `NotSimulated`.
- **It is a model, not the runtime.** Finish on testnet or a local node. simnet makes that the last step instead of every step.

## Layout

```
src/simnet/        the chain: state, reads, calls, epochs; scenarios, reports, CLI, pytest plugin
scenarios/         seven adversarial scenarios (TOML)
examples/          a subnet's whole life through the SDK
tools/             capture mainnet epochs, run the differential against a node
tests/             unit tests, mainnet shapes and 107 captured epochs
docs/              design notes, replay table, differential and robustness reports
```

## License

Apache-2.0. See [LICENSE](LICENSE).
