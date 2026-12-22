"""When does mainnet open timelocked weights: in the epoch block, in time to count, or after it?

    python tools/reveal_timing.py [--blocks 361] [--save rows.json] [--report reveal-timing.md]
    python tools/reveal_timing.py --rows rows.json [more.json ...] --report reveal-timing.md

Follows new mainnet blocks as they come, read-only, a few reads per block; 361 blocks are one epoch of
every subnet at the default tempo, about 72 minutes. For each `TimelockedWeightsRevealed` event it
notes how many blocks have passed since that subnet's epoch.
"""

import argparse
import asyncio
import json
import pathlib
from collections import Counter, defaultdict

MECHANISMS = 4096  # a storage index is mechanism * 4096 + netuid


async def follow(network: str, blocks: int) -> dict:
    import bittensor as bt

    rows, unread = [], []
    async with bt.Subtensor(network) as client:
        sub = client._substrate
        first = block = await client.block()
        while block < first + blocks:
            if await client.block() <= block:
                await asyncio.sleep(6)
                continue
            try:
                at = await sub.block_hash(block)
                events = await sub.query("System", "Events", [], block_hash=at)
                opened = [e["attributes"] for e in events or []
                          if e["module_id"] == "SubtensorModule" and e["event_id"] == "TimelockedWeightsRevealed"]
                if opened:
                    epochs = {int(n): int(b) for n, b in
                              await sub.query_map("SubtensorModule", "LastEpochBlock", [], block_hash=at)}
                    rows += [[block, int(n), str(who), block - epochs[int(n) % MECHANISMS]] for n, who in opened]
            except Exception as e:  # a public endpoint may drop a read: leave the block out and say so
                unread.append(block)
                print(f"block {block}: {type(e).__name__}: {str(e)[:100]}", flush=True)
                await asyncio.sleep(10)
            block += 1
    return {"first": first, "last": block - 1, "blocks": blocks, "bad": len(unread), "rows": rows}


def report(runs: list[dict]) -> str:
    runs = sorted(runs, key=lambda run: run["first"])
    rows = [row for run in runs for row in run["rows"]]
    unread = sum(run["bad"] for run in runs)
    ranges = " and ".join(f"{run['first']:,} to {run['last']:,}" for run in runs)
    if not rows:
        raise SystemExit("no timelocked weights were opened in these blocks: follow more of them")
    late = [r for r in rows if r[3] > 0]
    validators = defaultdict(set)
    for _, n, who, after in rows:
        validators[(n % MECHANISMS, who)].add(after > 0)
    kinds = Counter("both" if len(v) == 2 else "late" if True in v else "in time" for v in validators.values())
    offsets = Counter(r[3] for r in rows)
    lines = [
        "# When mainnet opens timelocked weights", "",
        f"Every `TimelockedWeightsRevealed` event of mainnet blocks {ranges}"
        + (f" ({unread} blocks could not be read)" if unread else "") + ",",
        "against the block of the subnet's last epoch. Made by `tools/reveal_timing.py`, read-only.", "",
        "| | |", "|---|---:|",
        f"| Blocks | {sum(run['last'] - run['first'] + 1 for run in runs):,} |",
        f"| Commits opened | {len(rows):,} |",
        f"| Subnets | {len({n % MECHANISMS for _, n, _, _ in rows})} |",
        f"| Opened in the epoch block, before the epoch is computed | {len(rows) - len(late):,} ({1 - len(late) / len(rows):.0%}) |",
        f"| Opened after it, so they count one epoch later | **{len(late):,} ({len(late) / len(rows):.0%})** |",
        f"| Validators (one per subnet) always in time / always late / both | {kinds['in time']} / {kinds['late']} / {kinds['both']} |",
        "", "| Blocks after the epoch | Commits |", "|---:|---:|"]
    lines += [f"| {k} | {v:,} |" for k, v in sorted(offsets.items()) if k <= 10]
    if rest := sum(v for k, v in offsets.items() if k > 10):
        lines.append(f"| more than 10 | {rest:,} |")
    lines += [
        "", "Why: the SDK encrypts weights to a drand round. It predicts the block of the reveal epoch and aims three blocks",
        "past it, so that the round is on the chain by then (`SECURITY_BLOCK_OFFSET` in the SDK's `bittensor-core`). The",
        "chain opens commits first and computes the epoch second, in the same block, then tries the sealed ones again at",
        "every block. A commit aimed three blocks past the epoch is therefore opened just after the epoch that was meant to",
        "use it. It counts in the next one, a full tempo later: 72 minutes at the default tempo of 360.", "",
        "simnet reads the round the SDK chose and does the same."]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--network", default="finney")
    parser.add_argument("--blocks", type=int, default=361)
    parser.add_argument("--rows", nargs="+", help="read rows saved earlier instead of following the chain")
    parser.add_argument("--save", help="save the rows here as JSON")
    parser.add_argument("--report", help="write the Markdown report here")
    args = parser.parse_args()
    if args.rows:
        runs = [json.loads(pathlib.Path(path).read_text()) for path in args.rows]
    else:
        runs = [asyncio.run(follow(args.network, args.blocks))]
        if args.save:
            pathlib.Path(args.save).write_text(json.dumps(runs[0]))
    text = report(runs)
    print(text)
    if args.report:
        pathlib.Path(args.report).write_text(text)


if __name__ == "__main__":
    main()
