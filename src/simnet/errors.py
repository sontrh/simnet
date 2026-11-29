"""Errors simnet raises or reports, built from the SDK's own chain-error catalog."""

from __future__ import annotations

from bittensor._generated.errors import ERRORS
from bittensor.error_map import DISPATCH_ERRORS
from bittensor.result import ChainError

_BY_NAME = {(info.pallet, info.name): info for info in ERRORS.values()}


class NotSimulated(ChainError):
    """The SDK asked for something simnet does not model. The message names it."""

    def __init__(self, what: str):
        super().__init__(
            f"simnet does not simulate {what}. Test this part against a local node, or open an issue.",
            "NotSimulated",
        )
        self.what = what


class DispatchFailed(Exception):
    """A call handler refused the call; carries the chain's error name."""

    def __init__(self, name: str, pallet: str = "SubtensorModule", detail: str = ""):
        info = _BY_NAME.get((pallet, name))
        if info is not None:
            docs = info.docs
        elif name in DISPATCH_ERRORS:  # BadOrigin and other errors raised outside any pallet
            docs, pallet = DISPATCH_ERRORS[name][1], ""
        else:
            raise ValueError(f"unknown chain error {pallet}.{name}")
        self.name = name
        self.pallet = pallet
        self.docs = docs + (f" ({detail})" if detail else "")
        super().__init__(f"{pallet}.{name}: {self.docs}")

    def chain_error(self) -> ChainError:
        return ChainError(self.docs, self.name)
