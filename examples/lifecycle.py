"""A subnet's whole life on simnet, driven only through the bittensor 11 SDK.

    python examples/lifecycle.py
"""

import bittensor as bt

import simnet

chain = simnet.Chain(log=True)
client = bt.Subtensor(network=simnet.NETWORK, substrate=chain)

owner = chain.account("Owner", tao=2_000)
validator = chain.account("Validator", tao=500)
miners = [chain.account(f"Miner{i}", tao=10) for i in range(3)]


def run(label, intent, wallet):
    n = len(chain.log)
    try:
        result = client.execute(intent, wallet)
        status = "ok" if result.success else f"FAILED: {result.message}"
        extra = {k: v for k, v in result.data.items() if k in ("netuid", "uid")} if result.success else ""
        print(f"{label:<28} {status} {extra or ''}")
        return result
    except Exception as e:
        print(f"{label:<28} RAISED {type(e).__name__}: {str(e)[:300]}")
        for line in chain.log[n:][-6:]:
            print("      ", line)
        raise SystemExit(1)


r = run("register subnet", bt.RegisterSubnet(hotkey_ss58=owner.hotkey_ss58), owner)
netuid = r.data["netuid"]
chain.advance(10)
run("start call", bt.StartCall(netuid=netuid), owner)
run("register validator", bt.BurnedRegister(netuid=netuid, hotkey_ss58=validator.hotkey_ss58), validator)
for m in miners:
    run(f"register {m.name}", bt.BurnedRegister(netuid=netuid, hotkey_ss58=m.hotkey_ss58), m)
run("stake 100 TAO on validator", bt.AddStake(hotkey_ss58=validator.hotkey_ss58, netuid=netuid, amount_tao=100), validator)
for i, m in enumerate(miners):
    run(f"serve axon {m.name}", bt.ServeAxon(netuid=netuid, ip="10.0.0.%d" % (i + 1), port=8091), m)

chain.advance_epoch(netuid)
chain.advance(100)
run("set weights", bt.SetWeights(netuid=netuid, uids=[2, 3, 4], weights=[0.5, 0.3, 0.2]), validator)
chain.advance_epoch(netuid)
chain.advance_epoch(netuid)

mg = client.subnets.metagraph(netuid)
print()
for nrn in mg:
    print(f"uid {nrn.uid}  permit {str(nrn.validator_permit):5}  incentive {float(nrn.incentive):.3f}  "
          f"dividends {float(nrn.dividends):.3f}  stake {nrn.total_stake}")
print(f"\nblock {client.block}, {len(chain.extrinsics)} extrinsics")
