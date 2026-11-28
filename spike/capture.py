"""Capture raw runtime-call shapes from mainnet once, as fixtures for the simulator."""
import json, asyncio, bittensor as bt
st = bt.Subtensor(network="finney")
sub = st._client._substrate
async def go():
    await sub.connect()
    out = {}
    out["get_metagraph"] = await sub.runtime_call("SubnetInfoRuntimeApi", "get_metagraph", [1])
    out["get_subnet_hyperparams_v3"] = await sub.runtime_call("SubnetInfoRuntimeApi", "get_subnet_hyperparams_v3", [1])
    out["get_neurons_lite"] = (await sub.runtime_call("NeuronInfoRuntimeApi", "get_neurons_lite", [1]))[:3]
    await sub.close()
    return out
o = st._run(go()) if hasattr(st, "_run") else asyncio.run(go())
def trim(v):
    if isinstance(v, list) and len(v) > 4 and not all(isinstance(x, int) for x in v[:4]): return v[:3]
    if isinstance(v, list) and len(v) > 8: return v[:3]
    if isinstance(v, dict): return {k: trim(x) for k, x in v.items()}
    return v
json.dump({k: trim(v) for k, v in o.items()}, open("spike/fixtures/mainnet-sn1-shapes.json", "w"), indent=1, default=str)
m = o["get_metagraph"]
print(len(m), "fields"); print({k: (type(v).__name__, (len(v) if isinstance(v, (list, dict)) else v) if not isinstance(v,(dict,)) else list(v)[:4]) for k, v in m.items()})
