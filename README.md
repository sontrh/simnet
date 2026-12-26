<p align="center">
  <img src="https://raw.githubusercontent.com/sontrh/simnet/main/docs/logo.png" alt="simnet logo: a terminal prompt above the name simnet" width="180">
</p>

<h1 align="center">simnet</h1>

<p align="center"><strong>Test your subnet before mainnet does.</strong></p>

<p align="center">
  <a href="https://github.com/sontrh/simnet/actions/workflows/ci.yml"><img src="https://github.com/sontrh/simnet/actions/workflows/ci.yml/badge.svg" alt="ci"></a>
  <a href="https://github.com/sontrh/simnet/actions/workflows/differential.yml"><img src="https://github.com/sontrh/simnet/actions/workflows/differential.yml/badge.svg" alt="differential"></a>
  <a href="https://github.com/sontrh/simnet/actions/workflows/real-subnets.yml"><img src="https://github.com/sontrh/simnet/actions/workflows/real-subnets.yml/badge.svg" alt="real subnets"></a>
  <a href="https://pypi.org/project/bittensor-simnet/"><img src="https://img.shields.io/pypi/v/bittensor-simnet" alt="PyPI version"></a>
</p>

Bittensor 11 removed `MockSubtensor` and tells developers to test against a local node. simnet is a simulated chain that plugs into the SDK's own `substrate=` seam instead: unmodified validator and miner code runs against it in-process, with no node, no Docker and no test TAO.

**[Try it in your browser](https://sontrh.github.io/simnet/try/)**: the real SDK on a simulated chain, nothing to install. Run a validator's test, buy an incentive with stake, replay 107 mainnet epochs.

An entry for the [2026 Bittensor Global Hackathon](https://www.hackquest.io/hackathons/2026-Bittensor-Global-Hackathon), Developer Tools & Infrastructure track.

| | |
|---|---|
| Install | `pip install bittensor-simnet` |
| Works with | bittensor 11.3.11 and newer 11.x, Python 3.10 to 3.13. A nightly job tests the newest SDK release. |
| Status | Working: a subnet's whole life, Yuma 2, Yuma 3 and Null epochs, commit-reveal, commitments, adversarial scenarios. Not modelled yet: see [Limits](#limits). |
| Checked against the chain | [107 real mainnet epochs](https://github.com/sontrh/simnet/blob/main/docs/replay.md) replayed to the chain's own rounding, and [72 calls and checks](https://github.com/sontrh/simnet/blob/main/docs/differential.md) with the same outcome on the official localnet node, runtime 602 |
| Tried on | the chain code of [three mainnet subnets](#on-real-subnets-code), as they publish it |
| Docs | [sontrh.github.io/simnet](https://sontrh.github.io/simnet/) · [design notes](https://github.com/sontrh/simnet/blob/main/docs/design.md) · [who it is for, and how it reaches them](https://github.com/sontrh/simnet/blob/main/docs/go-to-market.md) |
| Demo video | [youtu.be/seG5wbbsNy0](https://youtu.be/seG5wbbsNy0) (3:22) |

## Contents

- [The problem](#the-problem)
- [How it works](#how-it-works)
- [Test your own code](#test-your-own-code)
- [On real subnets' code](#on-real-subnets-code)
- [Attack your incentive mechanism](#attack-your-incentive-mechanism)
- [How close it is to the real chain](#how-close-it-is-to-the-real-chain)
- [Which tool for which question](#which-tool-for-which-question)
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

Most teams end up with the last one. Of the 32 mainnet subnets whose public code pins bittensor 11, 24 wrote their own stand-in for the chain ([list](https://github.com/sontrh/simnet/blob/main/docs/stand-ins.md)). Two of them call it a "minimal stand-in for the removed bt.MockSubtensor".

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
| Commit-reveal | timelocked commits, which `SetWeights` makes by itself when a subnet asks for them; manual commits by hash, and their reveal |
| Commitments | publish up to three fields on a subnet, plain or timelocked, within the space limit; timelocked ones open by themselves |
| Epochs | Yuma 2, Yuma 3, liquid alpha, Null; consensus, incentive, dividends, bonds, validator permits |

Rules worth knowing:

- **Time moves only when you say so.** `chain.advance(blocks)` and `chain.advance_epoch(netuid)` move the clock; each submitted call also takes one block.
- **An epoch runs every `tempo` blocks**, 100 by default here so that tests stay short.
- **A refusal carries the chain's name for it**, such as `StartCallNotReady` or `RevealTooEarly`, so code that handles errors can be tested too. The chain calls many refused weight calls just `BadRequest`; simnet does the same and adds the reason to the message.
- **Sealed weights really are encrypted.** The SDK encrypts them to a drand round as usual. simnet remembers what the SDK put in, and opens each commit when its drand round is due, without asking drand. `chain.reveals` lists every opened commit, and why one was dropped, which the real chain keeps to itself.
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
    simnet_chain.advance(50)  # past the weights rate limit

    # call your own validator here; this line stands in for it
    simnet_client.execute(bt.SetWeights(netuid=subnet.netuid, uids=uids, weights=[0.5, 0.3, 0.2]), validator)

    simnet_chain.advance_epoch(subnet.netuid)
    metagraph = simnet_client.subnets.metagraph(subnet.netuid)
    assert [round(float(metagraph.neuron(u).incentive), 3) for u in uids] == [0.5, 0.3, 0.2]
```

To test on a subnet with commit-reveal, pass `hyper={"commit_reveal_weights_enabled": True}` to `build_subnet`. Your validator code stays the same.

Outside pytest, connect a client yourself:

```python
chain = simnet.Chain()
client = bt.Subtensor(network=simnet.NETWORK, substrate=chain)
```

## On real subnets' code

The chain code of three mainnet subnets runs on simnet with no change. CI fetches it at a fixed commit and repeats this on every push ([tests](https://github.com/sontrh/simnet/tree/main/examples/real_subnets)):

| Subnet | Their code | What runs on simnet |
|---|---|---|
| 42, CADmind | [`cadmind_einstein/chain.py`](https://github.com/cadmindai/cadmind-einstein/blob/815fa5021406740d672a5cec5f247f1d0076e4e9/cadmind_einstein/chain.py) | reading the metagraph, stake dominance, hourly weights, the report's hash as a commitment |
| 78, Sentinel | [`sentinel/chain.py`](https://github.com/Ayoshiss/sentinel-subnet/blob/3adcda8a6c47e3bc07e3962b5535f2d37c4db88a/sentinel/chain.py) | publishing an axon, finding miners, permits, reading its manifest, all on the async client |
| 142, RADiant | [`chain/weights.py`](https://github.com/RADiant-subnet/RADiant-subnet/blob/4ec01ceb84bda9cf2780f3c029aa22e7590a44d7/chain/weights.py) | weights through commit-reveal, until the miners are paid |

The tests are ours and the code is theirs; the teams have not endorsed simnet.

## Attack your incentive mechanism

A scenario is a TOML file of validator and miner groups. Validators have a stake and a policy that turns their measurement of the miners into weights; miners have a true quality. Every action goes through the SDK.

```sh
simnet run scenarios/ --report report.md   # exits 1 if any scenario misses its expectations
```

What the shipped scenarios show ([full report](https://github.com/sontrh/simnet/blob/main/docs/robustness-report.md)):

| Scenario | Result |
|---|---|
| `baseline` | Incentive ranks miners exactly by quality. |
| `colluding-minority` | A third of the stake voting for its own weak miner is clipped: the colluders lose 97% of their dividends, and the miner gets only what its quality earns. |
| `colluding-majority` | 60% of the stake takes all miner incentive. **Fails on purpose**: `kappa` = 0.5 is the line. |
| `lazy-validator` | A validator that stops setting weights keeps earning until it goes inactive, then its bonds decay. |
| `sybil-miners` | Four hotkeys serving one model are each paid by quality, so the operator earns four times. |
| `weight-copier` | A validator that copies consensus earns 0.7% more per stake than honest ones. **Fails on purpose.** |
| `weight-copier-yuma3` | The same on Yuma 3: the copier's edge narrows to 0.2% but does not go away. **Fails on purpose.** |
| `weight-copier-commit-reveal` | With a reveal period of two epochs the copier's information is stale, and copying earns less than honest work. |

**How long must weights stay sealed before copying stops paying?** What copying the last consensus earns, compared with a fair share, as a mean of three random seeds ([full table](https://github.com/sontrh/simnet/blob/main/docs/reveal-period.md)):

| Reveal period | Yuma 2 | Yuma 3 |
|---|---:|---:|
| commit-reveal off | +0.7% | +0.4% |
| 1 epoch, the chain's default | +0.2% | -0.2% |
| 2 epochs | -0.2% | -0.7% |
| 3 epochs | -0.6% | -1.2% |
| 5 epochs | -1.2% | -2.1% |

**The reveal period is not the whole wait.** The SDK aims a commit's drand round three blocks past the start of the reveal epoch, when that block's results are already computed, so the weights count one tempo later. On mainnet [300 of 440 commits](https://github.com/sontrh/simnet/blob/main/docs/reveal-timing.md) on 55 subnets opened that way; the others were open by then and counted a tempo sooner. simnet follows the round each commit carries.

**A policy can be your own validator code.** Write `policy = "mypackage.weights:set_weights"`: a function that takes a `simnet.scenarios.View` (epoch, uid, the SDK client, this epoch's miner scores) and returns `{uid: weight}`.

## How close it is to the real chain

A simulator is worth as much as its distance from the real thing, so that distance is measured, in two ways.

**Real epochs, replayed.** `tools/capture_epochs.py` records a mainnet subnet's state one block before an epoch and what the chain computed in it. `simnet replay` runs simnet's epoch on the same state.

| | |
|---|---|
| Subnets | 107: 73 on Yuma 2, 24 on Yuma 3, 5 on Yuma 3 with liquid alpha, 5 on Null |
| Compared | consensus, incentive and dividends of every neuron |
| Largest error | two u16 steps (0.00003), which is the chain's own rounding |

**The same script on a real node.** `tools/differential.py` runs one scripted subnet on simnet and on the official localnet image (`ghcr.io/raofoundation/subtensor-localnet:v602`, the runtime mainnet runs): 72 steps, 26 of which must be refused (wrong origin, too early, out of bounds, already done). CI repeats it on every push. All 72 outcomes match, and the node's last epoch replays to within one u16 step ([report](https://github.com/sontrh/simnet/blob/main/docs/differential.md)).

These checks, and watching mainnet, found real mistakes, now fixed and tested. Among them:

- a subnet owner's hotkey may weight itself, and always holds a validator permit;
- under Null consensus every staker earns dividends by stake;
- timelocked weights open a few blocks after the reveal epoch starts, and count one tempo later;
- every new subnet starts on Yuma 3;
- an epoch comes every `tempo` blocks, not `tempo + 1`;
- a start call from someone who is not the owner is `BadOrigin`, and an early one `StartCallNotReady`.

## Which tool for which question

A model in-process is the right tool for some questions and the wrong one for others:

| Your question | Use |
|---|---|
| Does my validator and miner code work, on every commit? | simnet: your code's own SDK calls, in a unit test, with no network |
| What does a weight copier, a cartel or a sybil earn over many epochs, on a subnet that does not exist yet? | simnet's scenarios, with your weight-setting code as a policy |
| Who on my live subnet gains or loses if I change a setting? | [dryfork](https://github.com/edycutjong/dryfork) runs a past epoch on the chain's own runtime with your change in it; [subnetlint](https://github.com/lnvresearch/subnetlint) forecasts the next ones and lists what already looks wrong |
| Does it all still work on the real runtime? | the official [local node](https://www.bittensor.com/docs/guides/local-development), then testnet |

dryfork and subnetlint are other entries in this hackathon, described here from their own documentation of 26 December 2026.

## Try it

The [page](https://sontrh.github.io/simnet/try/) runs simnet without installing anything. To test your own code, `pip install bittensor-simnet` is enough. The example, the scenarios and the tests are in the repository, which needs git and Python 3.10 or newer:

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
python tools/reveal_timing.py                            # follow mainnet for an epoch: when do sealed weights open?
python tools/real_subnets.py                             # fetches and runs the three subnets' code: read it first

docker run -d -p 9944:9944 ghcr.io/raofoundation/subtensor-localnet:v602
python tools/differential.py ws://127.0.0.1:9944 --report differential.md
```

## Tests

- **Unit and replay** (`pytest`): 184 tests, 107 of them mainnet epochs. No network; under 10 seconds in CI, about 30 on a busy Orange Pi 5.
- **Shapes**: the keys and types of the rendered metagraph, neurons and hyperparameters are compared with captures from mainnet.
- **Scenarios**: CI runs all eight, and requires the five that should pass to pass.
- **Differential**: the run against a real node, on every push and once a week.
- **Real subnets**: the three subnets' code, on every push and once a week.
- **Browser**: the same 184 tests in the browser's Python, on the SDK core [built for it](https://github.com/sontrh/simnet/tree/main/tools/browser).
- **Nightly**: the suite against the newest bittensor release, because the seam belongs to the SDK and can move. It did in December 2026: registration changed to `register_limit` and Shield keys gained an expiry. simnet follows both.

## Limits

- **Commit-reveal is off on a new subnet**, to keep tests simple; on the chain it starts on.
- **Drand is taken as punctual.** simnet opens a commit at the block its round is due; on the chain the round arrives two or three blocks later. It can only open what the SDK sealed in the same process.
- **No stake pool pricing.** One TAO stakes as one alpha, so stake values differ from the chain's while the pattern of who is paid does not.
- **Registration price is fixed.** It does not rise and fall with demand.
- **No child keys, root network, sub-mechanisms, paid commitment channels, EVM, proxies or multisig.** Asking for them raises `NotSimulated`.
- **It is a model, not the runtime.** Finish on testnet or a local node. simnet makes that the last step instead of every step.

## Layout

```
src/simnet/        the chain: state, reads, calls, epochs; scenarios, reports, CLI, pytest plugin
scenarios/         eight adversarial scenarios (TOML)
examples/          a subnet's whole life through the SDK; tests of three real subnets' code
tools/             capture mainnet epochs, run the differential against a node, sweep the reveal period, run real subnets' code;
                   browser/: the SDK's core built for the browser
tests/             unit tests, mainnet shapes and 107 captured epochs
docs/              design notes, replay table, differential, robustness and reveal-period reports, go-to-market;
                   try/: the page that runs simnet in the browser
```

## License

Apache-2.0. See [LICENSE](https://github.com/sontrh/simnet/blob/main/LICENSE).
