"""simnet run SCENARIO.toml... [--report report.md]
simnet replay CAPTURE.json... [--report replay.md]

`run` runs each scenario on a fresh simulated chain, prints who earned what, and exits 1 if any
scenario misses its expectations, so it can gate CI. `replay` runs captured mainnet epochs through
simnet's epoch and prints the error against what the chain computed.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

from . import report, scenarios


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="simnet", description="A simulated Bittensor chain for testing subnet code.")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run adversarial scenarios and report who gets paid")
    run.add_argument("paths", nargs="+", help="scenario TOML files, or directories of them")
    run.add_argument("--report", help="write the Markdown report to this file")
    run.add_argument("--epochs", type=int, help="override every scenario's epoch count")
    run.add_argument("--seed", type=int, help="override every scenario's random seed")
    rep = sub.add_parser("replay", help="replay captured mainnet epochs and report simnet's error")
    rep.add_argument("paths", nargs="+", help="capture JSON files, or directories of them")
    rep.add_argument("--report", help="write the Markdown table to this file")
    args = parser.parse_args(argv)
    if args.command == "replay":
        return _replay(args, parser)

    files = _files(args.paths, "*.toml")
    if not files:
        parser.error("no scenario files found")

    results = []
    for path in files:
        scenario = scenarios.Scenario.load(str(path))
        if args.epochs is not None:
            scenario.epochs = args.epochs
            scenario.warmup = min(scenario.warmup, max(0, args.epochs // 3))
        if args.seed is not None:
            scenario.seed = args.seed
        result = scenarios.run(scenario)
        results.append(result)
        print(f"{'PASS' if result.passed else 'FAIL'}  {scenario.name}  (quality/incentive rank correlation {result.spearman:.2f})")
        for row in result.rows:
            print(f"      {row['group']:<12} {row['role']:<9} reward {row['share']:.3f}  fair {row['fair']:.3f}  ratio {row['ratio']:.2f}")
        for key, value, bound, ok in result.checks:
            if not ok:
                print(f"      expected {key} {bound}, got {value:.2f}")

    if args.report:
        pathlib.Path(args.report).write_text(report.markdown(results))
        print(f"report: {args.report}")
    return 0 if all(r.passed for r in results) else 1


def _files(paths: list[str], pattern: str) -> list[pathlib.Path]:
    files = []
    for p in map(pathlib.Path, paths):
        files += sorted(p.glob(pattern)) if p.is_dir() else [p]
    return files


def _replay(args, parser) -> int:
    from . import replay

    files = _files(args.paths, "*.json")
    if not files:
        parser.error("no capture files found")
    results = [replay.replay(str(f)) for f in files]
    for r in sorted(results, key=lambda r: r.netuid):
        errors = "  ".join(f"{k} {v:.4f}" for k, v in r.error.items())
        print(f"sn{r.netuid:<4} {r.name[:18]:<18} {errors}  {'; '.join(r.notes)}")
    if args.report:
        pathlib.Path(args.report).write_text(replay.markdown(results))
        print(f"report: {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
