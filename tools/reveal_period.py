"""How long must weights stay sealed before copying them stops paying?

    python tools/reveal_period.py [--report reveal-period.md]

Runs scenarios/weight-copier.toml with commit-reveal off and with reveal periods of 1 to 5 epochs, on
Yuma 2 and Yuma 3, over three random seeds, and reports what the copier earns per unit of stake
against the honest validators' fair share.
"""

import argparse
import pathlib

from simnet.scenarios import Scenario, run

SCENARIO = pathlib.Path(__file__).resolve().parent.parent / "scenarios" / "weight-copier.toml"
PERIODS, SEEDS = (0, 1, 2, 3, 5), (0, 1, 2)


def edge(yuma: int, period: int, seed: int) -> float:
    scenario = Scenario.load(str(SCENARIO))
    scenario.seed = seed
    scenario.hyper = {"yuma_version": yuma}
    if period:
        scenario.hyper |= {"commit_reveal_weights_enabled": True, "commit_reveal_period": period}
    return 100 * (run(scenario).metric("copier.ratio") - 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", help="write the Markdown table here")
    args = parser.parse_args()
    lines = ["# What the reveal period does to a weight copier", "",
             "What a validator that copies the last consensus earns per unit of stake, against its fair share. Mean of",
             f"{len(SEEDS)} seeds, lowest and highest in brackets. `scenarios/weight-copier.toml`: 120 epochs, miner quality drifting",
             "by 0.03 per epoch. Made by `tools/reveal_period.py`.", "",
             "| commit-reveal | Yuma 2 | Yuma 3 |", "|---|---:|---:|"]
    for period in PERIODS:
        cells = []
        for yuma in (2, 3):
            edges = [edge(yuma, period, seed) for seed in SEEDS]
            cells.append(f"{sum(edges) / len(edges):+.1f}% ({min(edges):+.1f} to {max(edges):+.1f})")
        name = "off" if not period else f"{period} epoch{'s' if period > 1 else ''}"
        lines.append(f"| {name} | {cells[0]} | {cells[1]} |")
        print(lines[-1], flush=True)
    lines += ["", "At a period of one epoch, the chain's default, the numbers are the same as with commit-reveal off: a commit",
              "made in an epoch is opened just before that epoch's results are computed, so it is no older than plain weights,",
              "and the last consensus is public either way. It does hide a validator's weights within the epoch, which this",
              "copier does not look at. Longer periods make the copier's information older than the honest validators'."]
    if args.report:
        pathlib.Path(args.report).write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
