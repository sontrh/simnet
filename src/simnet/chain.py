"""`Chain`: an in-process Bittensor chain behind the SDK's `Substrate` seam.

    import bittensor as bt
    import simnet

    chain = simnet.Chain()
    client = bt.Subtensor(network=simnet.NETWORK, substrate=chain)

Every method below is part of the SDK's `Substrate` protocol (bittensor/_substrate.py) unless it is
listed under "simnet API". Anything the SDK asks for that simnet does not model raises
`simnet.NotSimulated`, naming the storage item, runtime API or call.
"""

from __future__ import annotations

import functools
import hashlib
import random
from dataclasses import dataclass
from typing import Any, AsyncIterator, Optional

from bittensor.balance import Balance
from bittensor.result import ExtrinsicResult
from bittensor.sp_core import Keypair

from . import calls, commitments, epoch, reads, timelock
from .errors import DispatchFailed, NotSimulated
from .state import RAO, State

NETWORK = "ws://simnet.invalid:9944"


def _shield_public_key(seed: int = 7) -> bytes:
    """A well-formed ML-KEM-768 public key (1,184 bytes) for MEV Shield.

    The SDK encrypts shielded extrinsics to it. simnet never decrypts: the inner extrinsic was signed
    by simnet's own `sign_extrinsic`, so the chain already knows it and executes it when the carrier
    arrives, which is what the block author does on the real chain after decrypting.
    """
    rng = random.Random(seed)
    coeffs = [rng.randrange(3329) for _ in range(768)]  # three polynomials, coefficients mod q
    packed = bytearray()
    for i in range(0, 768, 2):
        a, b = coeffs[i], coeffs[i + 1]
        packed += bytes([a & 0xFF, (a >> 8) | ((b & 0xF) << 4), b >> 4])
    return bytes(packed) + bytes(rng.randrange(256) for _ in range(32))  # a label for explorer links; nothing connects to it
BLOCK_TIME = 12.0


@functools.lru_cache(maxsize=None)
def _keypair(uri: str) -> Keypair:
    """Derive a dev key once: derivation from a URI is slow by design (about 2 ms each)."""
    return Keypair.create_from_uri(uri)


@dataclass
class Account:
    """A dev wallet (coldkey //Name, hotkey //Name//hot) in the shape the SDK's `wallet=` accepts."""

    name: str

    @property
    def coldkey(self) -> Keypair:
        return _keypair(f"//{self.name}")

    @property
    def coldkeypub(self) -> Keypair:
        return self.coldkey

    @property
    def hotkey(self) -> Keypair:
        return _keypair(f"//{self.name}//hot")

    @property
    def ss58(self) -> str:
        return self.coldkey.ss58_address

    @property
    def hotkey_ss58(self) -> str:
        return self.hotkey.ss58_address


class Chain:
    """The simulated chain. Holds a `State`, serves reads, applies calls, runs epochs."""

    def __init__(self, state: Optional[State] = None, *, log: bool = False):
        self.state = state or State()
        self.state.sudo_key = self.state.sudo_key or Account("Alice").ss58
        self.token_symbols: dict[int, str] = {}
        self.log: Optional[list[str]] = [] if log else None
        self.extrinsics: list[dict] = []  # every applied or refused call, in order
        # every timelocked commit the chain opened: block, netuid, hotkey, commit_block and error. The real
        # chain drops a commit it cannot apply without telling anyone; here `error` says why.
        self.reveals: list[dict] = []
        self._signed: dict[str, tuple[object, str]] = {}  # inner hash -> (call, signer), not yet run
        self._receipts: dict[str, tuple[int, ExtrinsicResult]] = {}  # inner hash -> (block, result)
        self._shield_key = _shield_public_key()
        timelock.watch()

    # simnet API -------------------------------------------------------------------------------

    def account(self, name: str, tao: float = 0) -> Account:
        """A dev account, funded with `tao` free TAO."""
        acct = Account(name)
        if tao:
            self.state.balances[acct.ss58] = self.state.balances.get(acct.ss58, 0) + int(tao * RAO)
            self.state.total_issuance += int(tao * RAO)
        return acct

    def advance(self, blocks: int = 1) -> None:
        """Move the clock forward, running each subnet's epoch when its tempo comes round."""
        for _ in range(blocks):
            self.state.block += 1
            for subnet in self.state.subnets.values():
                if subnet.commitments:
                    commitments.reveal(self.state, subnet)
                if subnet.timelocked:
                    self.reveals += calls.reveal_timelocked(self.state, subnet)
                if subnet.epoch_due(self.state.block):
                    subnet.last_epoch = self.state.block
                    subnet.epoch_index += 1
                    epoch.run(self.state, subnet)
                    subnet.last_step = self.state.block

    def advance_epoch(self, netuid: int) -> None:
        """Advance to just after the subnet's next epoch."""
        subnet = self.state.subnets[netuid]
        due = subnet.last_epoch + int(subnet.hyper["tempo"])
        self.advance(max(1, due - self.state.block))

    def _trace(self, line: str) -> None:
        if self.log is not None:
            self.log.append(line)

    # Lifecycle --------------------------------------------------------------------------------

    def balance(self, rao: int, netuid: int = 0) -> Balance:
        return Balance.from_rao(rao, netuid) if netuid else Balance.from_rao(rao)

    async def connect(self) -> None:
        pass

    async def close(self) -> None:
        pass

    # Reads ------------------------------------------------------------------------------------

    async def block_hash(self, block: Optional[int] = None) -> Optional[str]:
        number = self.state.block if block is None else int(block)
        if number > self.state.block:
            return None  # not produced yet
        return "0x" + hashlib.blake2b(f"simnet-block-{number}".encode(), digest_size=32).hexdigest()

    async def block_number(self) -> int:
        return self.state.block

    async def finalized_block_number(self) -> int:
        return self.state.block

    async def block_time(self) -> float:
        return BLOCK_TIME

    async def spec_version(self, block_hash: Optional[str] = None) -> int:
        return 602

    async def query(self, module: str, storage_function: str, params: Optional[list] = None,
                    block_hash: Optional[str] = None) -> Any:
        fn = reads.STORAGE.get((module, storage_function))
        self._trace(f"query {module}.{storage_function} {params or ''}")
        if fn is None:
            raise NotSimulated(f"the storage item {module}.{storage_function}")
        value = fn(self.state, tuple(params or ()))
        return None if value is reads.MISSING else value

    async def storage_exists(self, module, storage_function, params=None, block_hash=None) -> bool:
        return await self.query(module, storage_function, params, block_hash) is not None

    async def map_has_entries(self, module, storage_function, params, block_hash=None) -> bool:
        return bool(await self.query_map(module, storage_function, params, block_hash))

    async def query_map(self, module: str, storage_function: str, params: Optional[list] = None,
                        block_hash: Optional[str] = None) -> list[tuple[Any, Any]]:
        fn = reads.STORAGE.get((module, storage_function))
        self._trace(f"query_map {module}.{storage_function} {params or ''}")
        if fn is None:
            raise NotSimulated(f"the storage map {module}.{storage_function}")
        rows = fn(self.state, tuple(params or ()))
        return list(rows) if isinstance(rows, list) else []

    async def query_batch(self, module: str, storage_function: str, param_sets: list[list],
                          block_hash: Optional[str] = None) -> list[Any]:
        return [await self.query(module, storage_function, p, block_hash) for p in param_sets]

    async def runtime_call(self, api: str, method: str, params: list, block_hash: Optional[str] = None) -> Any:
        fn = reads.RUNTIME.get((api, method))
        self._trace(f"runtime_call {api}.{method} {params}")
        if fn is None:
            raise NotSimulated(f"the runtime API {api}.{method}")
        return fn(self.state, params if isinstance(params, dict) else list(params))

    async def constant(self, module: str, name: str, block_hash: Optional[str] = None) -> Any:
        constants = {
            ("SubtensorModule", "InitialStartCallDelay"): self.state.start_call_delay,
            ("Balances", "ExistentialDeposit"): 500,
            ("Commitments", "MaxFields"): commitments.MAX_FIELDS,
        }
        if (module, name) not in constants:
            raise NotSimulated(f"the constant {module}.{name}")
        return constants[(module, name)]

    async def decode_scale(self, type_string: str, data: Any) -> Any:
        raise NotSimulated(f"SCALE decoding ({type_string})")

    async def decode_commitment_registration(self, data: Any, block_hash: Optional[str] = None) -> Any:
        raise NotSimulated("commitment registrations")

    async def blocks(self, *, finalized: bool = False) -> AsyncIterator[dict]:
        raise NotSimulated("block subscriptions (use chain.advance())")
        yield {}  # pragma: no cover

    async def events(self, block_hash: Optional[str] = None) -> list[dict]:
        return []

    async def get_block(self, block_number: Optional[int] = None, block_hash: Optional[str] = None) -> Optional[dict]:
        number = self.state.block if block_number is None else int(block_number)
        return {"header": {"number": number, "hash": await self.block_hash(number)}, "extrinsics": []}

    # Calls and fees ---------------------------------------------------------------------------

    async def compose(self, call) -> Any:
        return call

    async def estimate_fee(self, call, keypair, *, period: Optional[int] = None) -> Balance:
        return Balance.from_rao(0)

    async def estimate_weight(self, call, keypair, *, period: Optional[int] = None) -> dict:
        return {"ref_time": 0, "proof_size": 0}

    async def account_next_index(self, address: str) -> int:
        return sum(1 for x in self.extrinsics if x["signer"] == address)

    async def mev_next_key(self) -> Optional[tuple[bytes, int]]:
        """The Shield key and the block it expires at (exclusive), three blocks on as pallet-shield sets it."""
        return self._shield_key, self.state.block + 3

    async def reserve_nonce_pair(self, address: str) -> int:
        return await self.account_next_index(address)  # calls run one at a time: nobody can take the pair

    def release_nonce_reservation(self, address: str, first: int, count: int) -> None:
        pass

    async def sign_extrinsic(self, call, keypair, *, nonce: int, period: int, **signing) -> tuple[bytes, str]:
        digest = hashlib.blake2b(
            repr((call.module, call.function, sorted(call.params.items(), key=str), keypair.ss58_address, nonce)).encode(),
            digest_size=32,
        ).hexdigest()
        inner_hash = "0x" + digest
        self._signed[inner_hash] = (call, keypair.ss58_address)
        return b"simnet-inner:" + bytes.fromhex(digest), inner_hash

    async def find_extrinsic(self, extrinsic_hash: str, block_hash: str) -> Optional[ExtrinsicResult]:
        receipt = self._receipts.get(extrinsic_hash)
        if receipt is None or await self.block_hash(receipt[0]) != block_hash:
            return None
        return receipt[1]

    # Writes -----------------------------------------------------------------------------------

    async def submit(self, call, keypair, *, nonce=None, period=None, wait_for_inclusion: bool = True,
                     wait_for_finalization: bool = True, **signing) -> ExtrinsicResult:
        return await self._apply(call, keypair.ss58_address)

    async def _apply(self, call, signer: str) -> ExtrinsicResult:
        module, function, params = call.module, call.function, dict(call.params)
        self._trace(f"submit {module}.{function} by {signer[:8]}")
        self.advance()  # each extrinsic gets its own block, so receipts are unambiguous
        if (module, function) == ("MevShield", "submit_encrypted"):
            return await self._apply_shielded(signer)
        return await self._execute(call, signer)

    async def _apply_shielded(self, signer: str) -> ExtrinsicResult:
        """The carrier lands; its inner extrinsic (the signer's latest signed one) runs in the same block."""
        pending = [h for h, (_, who) in self._signed.items() if who == signer]
        if not pending:
            raise NotSimulated("a shielded extrinsic that was not signed through this chain")
        inner_hash = pending[-1]
        inner_call, _ = self._signed.pop(inner_hash)
        inner = await self._execute(inner_call, signer)
        self._receipts[inner_hash] = (self.state.block, inner)
        return ExtrinsicResult(success=True, message="Success", block_hash=await self.block_hash(),
                               extrinsic_id=f"{self.state.block}-0001", fee=Balance.from_rao(0),
                               events=[{"event": {"module_id": "MevShield", "event_id": "EncryptedSubmitted",
                                                  "attributes": {"who": signer}}, "extrinsic_idx": 1}])

    async def _execute(self, call, signer: str) -> ExtrinsicResult:
        module, function, params = call.module, call.function, dict(call.params)
        block_hash = await self.block_hash()
        record = {"block": self.state.block, "signer": signer, "module": module, "function": function, "params": params}
        extrinsic_id = f"{self.state.block}-0001"
        try:
            calls.guard(self.state, signer, module, function, params)
            events = calls.dispatch(self.state, signer, module, function, params)
        except DispatchFailed as failure:
            self.extrinsics.append({**record, "error": failure.name})
            return ExtrinsicResult(success=False, message=failure.docs, block_hash=block_hash,
                                   extrinsic_id=extrinsic_id, fee=Balance.from_rao(0),
                                   error=failure.chain_error())
        self.extrinsics.append({**record, "error": None})
        events = [{**e, "extrinsic_idx": 1} for e in events]
        return ExtrinsicResult(success=True, message="Success", block_hash=block_hash, extrinsic_id=extrinsic_id,
                               fee=Balance.from_rao(0), events=events)

    async def submit_signed(self, extrinsic, keypair, **kw) -> ExtrinsicResult:
        raise NotSimulated("pre-signed extrinsics")

    def __getattr__(self, name: str):
        # The rest of the Substrate protocol (offline signing, multisig, shielded submission, ...)
        if name.startswith("_"):
            raise AttributeError(name)

        async def not_simulated(*args, **kwargs):
            raise NotSimulated(f"Substrate.{name}")

        return not_simulated
