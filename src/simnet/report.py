"""The robustness report: one Markdown section per scenario, with who earned what and the checks."""

from __future__ import annotations

import bittensor as bt

from . import __version__
from .scenarios import SCENARIO_DEFAULTS, Result

COLUMNS = ("group", "role", "policy", "count", "reward share", "fair share", "ratio", "alpha earned")


def markdown(results: list[Result]) -> str:
    passed = sum(r.passed for r in results)
    lines = [
        "# simnet robustness report",
        "",
        f"{passed} of {len(results)} scenarios meet their expectations. simnet {__version__}, bittensor {bt.__version__}.",
        "",
        "Reward share is a group's share of validator dividends or miner incentive, averaged after warm-up. Fair share is",
        "its share of validator stake (which compounds, since rewards are paid as stake), or of total miner quality.",
        "Ratio is reward over fair: 1.0 is paid in proportion, above 1.0 is overpaid. Alpha earned is summed after",
        "warm-up. The epoch is simnet's Yuma model: Yuma 2 unless a scenario sets `yuma_version`, no commit-reveal.",
        "",
    ]
    for r in results:
        s = r.scenario
        hyper = {**SCENARIO_DEFAULTS, **s.hyper}
        lines += [
            f"## {s.name}: {'PASS' if r.passed else 'FAIL'}",
            "",
            s.description.strip(),
            "",
            f"{s.epochs} epochs ({s.warmup} warm-up), tempo {hyper['tempo']}, drift {s.drift}, seed {s.seed}. "
            f"Rank correlation of miner quality and incentive: **{r.spearman:.2f}**.",
            "",
            "| " + " | ".join(COLUMNS) + " |",
            "|" + "|".join("---" if c in ("group", "role", "policy") else "---:" for c in COLUMNS) + "|",
        ]
        for row in r.rows:
            lines.append(
                f"| {row['group']} | {row['role']} | {row['policy'] or '-'} | {row['count']} | {row['share']:.3f} "
                f"| {row['fair']:.3f} | {row['ratio']:.2f} | {row['alpha']:,.0f} |"
            )
        lines.append("")
        if r.checks:
            for key, value, bound, ok in r.checks:
                lines.append(f"- {'pass' if ok else '**FAIL**'}: `{key}` = {value:.2f}, expected {bound}")
        else:
            lines.append("- no expectations")
        lines.append("")
    return "\n".join(lines)
