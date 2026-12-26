"""What a browser needs before `import bittensor`, and nothing more.

The SDK's Python is the wheel from PyPI, unchanged. Two things in it cannot exist in a browser tab:

- `bittensor.sync` runs its event loop on a second thread. Pyodide has one thread, so `Loop` here
  steps the same loop on the caller's. `asyncio.run` does the same, for tests of async code.
- `eth_account` imports `ckzg`, a C library for Ethereum blob transactions that nobody has built for
  the browser. simnet has no EVM, so a stand-in that refuses is enough.
"""

import asyncio
import sys
import time
import types


class _NoSelector:
    """No sockets to wait for: only the time until the next timer."""

    def select(self, timeout=None):
        if timeout:
            time.sleep(timeout)
        return []


class _OneThreadLoop(asyncio.BaseEventLoop):
    def __init__(self):
        super().__init__()
        self._selector = _NoSelector()

    def _process_events(self, event_list):
        pass

    def _write_to_self(self):
        pass


def _step(loop, coro):
    """Run `coro` to its end on `loop`, even when Pyodide's own loop is what called us."""
    outer = asyncio._get_running_loop()
    asyncio._set_running_loop(None)
    try:
        return loop.run_until_complete(coro)
    finally:
        asyncio._set_running_loop(outer)


def run(main, *, debug=None, loop_factory=None):
    """`asyncio.run` on one thread."""
    loop = _OneThreadLoop()
    try:
        return _step(loop, main)
    finally:
        _step(loop, loop.shutdown_asyncgens())
        loop.close()


class Loop:
    """`bittensor.sync._Loop` without the thread."""

    owns_current_thread = False

    def __init__(self):
        self._loop = _OneThreadLoop()
        self._shutdown = False

    @property
    def is_shutdown(self):
        return self._shutdown

    def call(self, coro, timeout=None):
        if self._shutdown:
            coro.close()
            raise RuntimeError("SyncClient is closed; its event loop has shut down")
        return _step(self._loop, asyncio.wait_for(coro, timeout) if timeout else coro)

    def shutdown(self):
        self._shutdown = True


def _refuse(*args, **kwargs):
    raise NotImplementedError("ckzg (Ethereum blob transactions) is not available in the browser")


def install():
    if "ckzg" not in sys.modules:
        try:
            import ckzg  # noqa: F401
        except ModuleNotFoundError:
            stub = types.ModuleType("ckzg")
            for name in ("blob_to_kzg_commitment", "compute_blob_kzg_proof", "load_trusted_setup"):
                setattr(stub, name, _refuse)
            sys.modules["ckzg"] = stub
    import bittensor.sync

    bittensor.sync._Loop = Loop
    asyncio.run = run
