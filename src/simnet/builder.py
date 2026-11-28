"""Set up a running subnet in one call, through the SDK, the way a team would on a real chain."""

from __future__ import annotations

from dataclasses import dataclass, field

import bittensor as bt

from .chain import Account, Chain


@dataclass
class SubnetHandle:
    netuid: int
    owner: Account
    validators: list[Account] = field(default_factory=list)
    miners: list[Account] = field(default_factory=list)

    def uid(self, chain: Chain, account: Account) -> int:
        uid = chain.state.subnets[self.netuid].uid_of(account.hotkey_ss58)
        if uid is None:
            raise KeyError(f"{account.name} is not registered on netuid {self.netuid}")
        return uid


def _ok(result: bt.ExtrinsicResult, what: str) -> bt.ExtrinsicResult:
    if not result.success:
        raise RuntimeError(f"simnet setup failed to {what}: {result.message}")
    return result


def build_subnet(
    chain: Chain,
    client,
    *,
    validators: int | list[float] = 1,
    miners: int = 3,
    stake_tao: float = 100,
    hyper: dict | None = None,
    prefix: str = "",
) -> SubnetHandle:
    """Register and start a subnet, register validators and miners, stake on the validators, and run
    one epoch so the validators hold permits.

    `validators` is a count (each staked `stake_tao`) or a list of stakes in TAO, one per validator.
    `hyper` sets owner hyperparameters before anyone registers.
    """
    stakes = [stake_tao] * validators if isinstance(validators, int) else list(validators)
    owner = chain.account(f"{prefix}Owner", tao=chain.state.network_lock_cost / 1e9 + 100)
    netuid = _ok(client.execute(bt.RegisterSubnet(hotkey_ss58=owner.hotkey_ss58), owner), "register the subnet").data["netuid"]
    for name, value in (hyper or {}).items():
        chain.state.subnets[netuid].hyper[name] = value
    chain.advance(chain.state.start_call_delay)
    _ok(client.execute(bt.StartCall(netuid=netuid), owner), "start the subnet")

    handle = SubnetHandle(netuid, owner)
    for i, stake in enumerate(stakes):
        v = chain.account(f"{prefix}Validator{i}", tao=stake + 10)
        _ok(client.execute(bt.BurnedRegister(netuid=netuid, hotkey_ss58=v.hotkey_ss58), v), f"register {v.name}")
        if stake:
            _ok(client.execute(bt.AddStake(hotkey_ss58=v.hotkey_ss58, netuid=netuid, amount_tao=stake), v), f"stake on {v.name}")
        handle.validators.append(v)
    for i in range(miners):
        m = chain.account(f"{prefix}Miner{i}", tao=10)
        _ok(client.execute(bt.BurnedRegister(netuid=netuid, hotkey_ss58=m.hotkey_ss58), m), f"register {m.name}")
        handle.miners.append(m)
    chain.advance_epoch(netuid)
    return handle
