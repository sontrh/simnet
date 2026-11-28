"""Day-1 spike: can unmodified bittensor v11 code run against an in-process fake chain?

Every Substrate method the SDK touches is logged. Methods the spike has not implemented
raise NotSimulated with their name, so each run shows the next thing to build.
"""

import copy
import hashlib
import json
import pathlib
import sys
from dataclasses import dataclass

import bittensor as bt
from bittensor.balance import Balance
from bittensor.result import ExtrinsicResult
from bittensor.sp_core import Keypair

CALLS: list[str] = []


from bittensor.result import ChainError


class NotSimulated(ChainError):
    pass


@dataclass
class Dev:
    """A KeyedWallet built from dev URIs, as the SDK docs suggest for test doubles."""

    name: str

    @property
    def coldkey(self):
        return Keypair.create_from_uri(f"//{self.name}")

    @property
    def coldkeypub(self):
        return self.coldkey

    @property
    def hotkey(self):
        return Keypair.create_from_uri(f"//{self.name}//hot")


class SpikeSubstrate:
    token_symbols: dict[int, str] = {}

    def __init__(self):
        self.height = 1000
        self.submitted: list[tuple] = []
        # (module, item) -> {params tuple: value}; () for plain values
        self.storage: dict[tuple[str, str], dict[tuple, object]] = {
            ("SubtensorModule", "TokenSymbol"): {(0,): b"\xce\xa4", (1,): b"\xce\xb1"},
        }
        self.template = json.loads(
            (pathlib.Path(__file__).parent / "fixtures/mainnet-sn1-shapes.json").read_text())
        # one subnet, netuid 1: uid 0 validator (Alice), uids 1-2 miners
        self.neurons = [Dev("Alice"), Dev("Bob"), Dev("Charlie")]
        self.weights: dict[int, list[tuple[int, int]]] = {}
        self.last_update = [self.height - 200] * 3
        hot = [d.hotkey.ss58_address for d in self.neurons]
        put = lambda item, value, *key: self.storage.setdefault(("SubtensorModule", item), {}).__setitem__(key, value)
        for uid, hk in enumerate(hot):
            put("Uids", uid, 1, hk)
            put("Keys", hk, 1, uid)
        put("CommitRevealWeightsEnabled", False, 1)
        put("WeightsSetRateLimit", 100, 1)
        put("LastUpdate", self.last_update, 1)
        put("MinAllowedWeights", 1, 1)
        put("MaxWeightsLimit", 65535, 1)
        put("SubnetEpochConsensus", 0, 1)
        put("MechanismCountCurrent", 1, 1)
        put("SubnetworkN", 3, 1)
        self.storage[("Commitments", "CommitmentOf")] = {}
        self.storage[("Commitments", "RevealedCommitments")] = {}

    def __getattr__(self, name):
        async def missing(*a, **kw):
            CALLS.append(f"MISSING {name}")
            raise NotSimulated(f"{name}{a!r}{kw!r}")

        return missing

    def balance(self, rao, netuid=0):
        return Balance.from_rao(rao, netuid) if netuid else Balance.from_rao(rao)

    async def connect(self):
        CALLS.append("connect")

    async def close(self):
        pass

    async def block_number(self):
        CALLS.append("block_number")
        return self.height

    async def block_hash(self, block=None):
        CALLS.append(f"block_hash {block}")
        return "0x" + hashlib.sha256(str(block or self.height).encode()).hexdigest()

    async def block_time(self):
        return 12.0

    async def spec_version(self, block_hash=None):
        return 497

    async def query(self, module, fn, params=None, block_hash=None):
        CALLS.append(f"query {module}.{fn} {params}")
        table = self.storage.get((module, fn))
        if table is None:
            raise NotSimulated(f"query {module}.{fn}")
        return table.get(tuple(params or ()))

    async def query_map(self, module, fn, params=None, block_hash=None):
        CALLS.append(f"query_map {module}.{fn} {params}")
        table = self.storage.get((module, fn))
        if table is None:
            raise NotSimulated(f"query_map {module}.{fn}")
        pre = tuple(params or ())
        return [(k[len(pre):][0] if len(k) - len(pre) == 1 else k[len(pre):], v)
                for k, v in table.items() if k[: len(pre)] == pre]

    async def runtime_call(self, api, method, params, block_hash=None):
        CALLS.append(f"runtime_call {api}.{method} {params}")
        if method == "get_metagraph" and params == [1]:
            return self.metagraph()
        raise NotSimulated(f"runtime_call {api}.{method}")

    def metagraph(self):
        m = copy.deepcopy(self.template["get_metagraph"])
        n = len(self.neurons)
        m.update(block=self.height, num_uids=n, name=list(b"simnet"), symbol=list("α".encode()),
                 commit_reveal_weights_enabled=False,
                 identity={**m["identity"], "subnet_name": "simnet", "github_repo": "", "subnet_url": ""})
        for key, value in list(m.items()):
            if isinstance(value, list) and key not in ("name", "symbol"):
                m[key] = [copy.deepcopy(value[0]) if value else 0 for _ in range(n)] if value else []
        m["hotkeys"] = [d.hotkey.ss58_address for d in self.neurons]
        m["coldkeys"] = [d.coldkey.ss58_address for d in self.neurons]
        m["tao_dividends_per_hotkey"] = [[hk, 0] for hk in m["hotkeys"]]
        m["alpha_dividends_per_hotkey"] = [[hk, 0] for hk in m["hotkeys"]]
        m["validator_permit"] = [True, False, False]
        m["active"] = [True] * n
        m["last_update"] = list(self.last_update)
        m["alpha_stake"] = [1000 * 10**9, 0, 0]
        m["total_stake"] = [1000 * 10**9, 0, 0]
        return m

    async def compose(self, call):
        CALLS.append(f"compose {call!r}"[:200])
        return call

    async def submit(self, call, keypair, **kw):
        CALLS.append(f"submit by {keypair.ss58_address[:8]}")
        self.submitted.append((call, keypair.ss58_address))
        CALLS.append(f"   call = {call!r}"[:400])
        self.height += 1
        return ExtrinsicResult(success=True, message="included in simnet")


def main():
    sim = SpikeSubstrate()
    client = bt.Subtensor(network="ws://simnet.invalid:9944", substrate=sim)
    steps = [
        ("block", lambda: client.block),
        ("metagraph", lambda: client.read("metagraph", netuid=1)),
        ("metagraph neurons", lambda: [(n.uid, n.hotkey[:8], n.validator_permit) for n in client.subnets.metagraph(1)]),
        ("set_weights", lambda: client.execute(bt.SetWeights(netuid=1, uids=[0, 1], weights=[0.7, 0.3]), Dev("Alice"))),
    ]
    for label, step in steps:
        n = len(CALLS)
        try:
            out = step()
            res = repr(out)[:200]
        except Exception as e:
            res = f"{type(e).__name__}: {str(e)[:300]}"
        print(f"\n## {label}: {res}")
        for c in CALLS[n:]:
            print("   ", c[:220])
    client.close()


if __name__ == "__main__":
    sys.exit(main())
