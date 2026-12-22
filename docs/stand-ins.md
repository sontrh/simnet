# Who writes their own stand-in for the chain

Bittensor 11 removed `MockSubtensor`. These are the mainnet subnets whose public repository, as named in the
subnet's on-chain identity, pins bittensor 11 in its requirements, read on 22 December 2026. The last column is
a class in their code that stands in for the chain, its client or its metagraph; many have more than one.

**24 of 32** have one. A small fake is often the right tool. The table shows how much of the same work is
done again for each subnet.

| netuid | subnet | repository | stand-in |
|---:|---|---|---|
| 6 | Numinous | [numinouslabs/numinous](https://github.com/numinouslabs/numinous) | none found |
| 7 | Tensorader | [Tensorader/subnet](https://github.com/Tensorader/subnet) | none found |
| 10 | Pareton | [Pareton-ai/pareton](https://github.com/Pareton-ai/pareton) | `_FakeSubtensor` in `tests/test_e2e_rounds.py` |
| 22 | Desearch | [datura-ai/desearch](https://github.com/datura-ai/desearch) | `FakeSubtensor` in `tests/validators/test_weights.py` |
| 23 | Trishool | [TrishoolAI/trishool-phase2](https://github.com/TrishoolAI/trishool-phase2) | none found |
| 24 | ms.computer | [misscomputer/mscomputer-miner](https://github.com/misscomputer/mscomputer-miner) | `MockChain` in `src/mscomputer_subnet/chain.py` |
| 34 | Yugos | [BitMind-AI/yugos](https://github.com/BitMind-AI/yugos) | none found |
| 35 | TTedu | [telureo/ttedu-subnet](https://github.com/telureo/ttedu-subnet) | none found |
| 36 | Weir | [weircompute/weir-subnet](https://github.com/weircompute/weir-subnet) | none found |
| 39 | Kokoah | [kokoahdotcom/kokoah-subnet](https://github.com/kokoahdotcom/kokoah-subnet) | `_FakeChain` in `tests/test_validator_loop.py` |
| 40 | Ralph | [RalphLabsAI/ralph](https://github.com/RalphLabsAI/ralph) | `FakeSubtensor` in `tests/test_miner_submit_cli.py` |
| 41 | Almanac | [corvxai/almanac](https://github.com/corvxai/almanac) | `_StubMetagraph` in `tests/validator/test_validator_scoring_step.py` |
| 42 | CADmind | [cadmindai/cadmind-einstein](https://github.com/cadmindai/cadmind-einstein) | `FakeSubtensor` in `tests/test_einstein_chain.py` |
| 48 | Quantum Compute | [qbittensor-labs/quantum-compute](https://github.com/qbittensor-labs/quantum-compute) | `MockSubtensor` in `qbittensor/mock.py` |
| 55 | NIOME | [genomesio/subnet-niome](https://github.com/genomesio/subnet-niome) | `FakeChain` in `tests/fakechain.py` |
| 63 | Enigma | [qbittensor-labs/enigma](https://github.com/qbittensor-labs/enigma) | `MockSubtensor` in `qbittensor/mock.py` |
| 65 | True Performance Network | [taofu-labs/true-performance-network](https://github.com/taofu-labs/true-performance-network) | `FakeMetagraph` in `src/validator/tests/test_validator.py` |
| 69 | Herald | [HeraldMedia/herald](https://github.com/HeraldMedia/herald) | `FakeChain` in `tests/news/test_watchdog.py` |
| 75 | Hippius | [thenervelab/thebrain](https://github.com/thenervelab/thebrain) | none found |
| 78 | Sentinel | [Ayoshiss/sentinel-subnet](https://github.com/Ayoshiss/sentinel-subnet) | `FakeChain` in `tests/test_run_validator.py` |
| 82 | Noah | [Vora-Inc/NOAH](https://github.com/Vora-Inc/NOAH) | `FakeChain` in `noah/reports/tests/test_submit.py` |
| 90 | KubeTEE | [KubeTEE-AI/kubetee-subnet](https://github.com/KubeTEE-AI/kubetee-subnet) | `FakeChain` in `validator/tests/test_rancher_proxy.py` |
| 91 | cascade | [TensorLink-AI/cascade](https://github.com/TensorLink-AI/cascade) | `_FakeSubtensor` in `tests/unit/test_weights.py` |
| 92 | REAX | [reaxlabs/reax-subnet](https://github.com/reaxlabs/reax-subnet) | `FakeChain` in `tests/test_remote_competitions.py` |
| 99 | Axonry | [AxOrganization/axonry](https://github.com/AxOrganization/axonry) | `FakeChain` in `tests/test_e2e.py` |
| 101 | Tag101 | [tag101-ai/tag101](https://github.com/tag101-ai/tag101) | none found |
| 116 | Carbon | [carbonphysicsai/Carbon](https://github.com/carbonphysicsai/Carbon) | `FakeSubstrate` in `tests/cpu/test_topup_gamma.py` |
| 130 | Atlas | [atlas-compute/atlas-compute](https://github.com/atlas-compute/atlas-compute) | `FakeChain` in `tests/test_validator.py` |
| 131 | Unidroid | [Unidroid-AI/unidroid-subnet](https://github.com/Unidroid-AI/unidroid-subnet) | `FakeChain` in `tests/test_validator.py` |
| 132 | kitani | [kitani-inc/kitani-subnet](https://github.com/kitani-inc/kitani-subnet) | `FakeChain` in `validator/tests/test_validator.py` |
| 133 | signet | [Signtech-Lab/signet-subnet](https://github.com/Signtech-Lab/signet-subnet) | `FakeChain` in `tests/unit/test_validator_loop.py` |
| 142 | RADiant | [RADiant-subnet/RADiant-subnet](https://github.com/RADiant-subnet/RADiant-subnet) | `_FakeSubtensor` in `tests/weights/test_r7_weights_reveal.py` |
