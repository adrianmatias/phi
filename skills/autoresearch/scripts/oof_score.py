"""Score an autoresearch fold: pass rate with its interval, tokens, cost, wall, and paired delta.

usage (from the repo root, or pass --root PATH):
  python skills/autoresearch/scripts/oof_score.py results.jsonl [--baseline phi]

`results.jsonl` holds one JSON object per run:
  {"harness": "phi", "task": "r2_app_01", "fold": "r2", "pass": true, "turns": 3,
   "total_tokens": 9000, "uncached_tokens": 4000, "cached_tokens": 5000,
   "usd": 0.004, "wall_s": 12.1, "crash": false}

A rate without an interval is an anecdote, so every pass rate prints its Wilson 95% interval, and
the baseline comparison is paired by task (only tasks both arms ran count).
"""

import argparse
import json
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

Z_95 = 1.959963984540054


class Run(BaseModel):
    """One benchmark run as logged by the autoresearch loop."""

    model_config = ConfigDict(frozen=True, use_attribute_docstrings=True, extra="ignore")

    harness: str
    """Harness that produced the run."""
    task: str
    """Task identifier inside the fold."""
    fold: str = ""
    """Fold name the task belongs to."""
    passed: bool = Field(default=False, alias="pass")
    """True when the task's check succeeded."""
    turns: int = 0
    """Turns or tool steps the harness needed."""
    total_tokens: int = 0
    """Prompt plus completion tokens over the run."""
    uncached_tokens: int = 0
    """Input tokens served outside the prompt cache."""
    cached_tokens: int = 0
    """Input tokens served from the prompt cache."""
    usd: float = 0.0
    """Standardized API cost of the run in USD."""
    wall_s: float = 0.0
    """Wall-clock duration of the run in seconds."""
    crash: bool = False
    """True when the run crashed or timed out."""


@dataclass(frozen=True, slots=True)
class Interval:
    """A pass rate with its Wilson 95% confidence interval."""

    passed: int
    total: int

    @property
    def rate(self) -> float:
        """Observed pass rate in [0, 1]; 0 for an empty sample."""
        return self.passed / self.total if self.total else 0.0

    @property
    def bounds(self) -> tuple[float, float]:
        """Wilson 95% interval around the rate, clamped to [0, 1]."""
        if not self.total:
            return (0.0, 0.0)
        p = self.rate
        z2 = Z_95 * Z_95
        denom = 1 + z2 / self.total
        center = (p + z2 / (2 * self.total)) / denom
        spread = Z_95 * math.sqrt(p * (1 - p) / self.total + z2 / (4 * self.total**2)) / denom
        return (max(0.0, center - spread), min(1.0, center + spread))

    def render(self) -> str:
        """`p/n (rate%, [lo-hi%])` as printed in the summary table."""
        lo, hi = self.bounds
        return (
            f"{self.passed}/{self.total} ({self.rate * 100:.0f}%, [{lo * 100:.1f}-{hi * 100:.1f}%])"
        )


@dataclass(frozen=True, slots=True)
class Arm:
    """All runs of one harness, summarised the way the decision reads them."""

    harness: str
    runs: tuple[Run, ...]

    @classmethod
    def build(cls, harness: str, runs: list[Run]) -> Self:
        """Group one harness's runs."""
        return cls(harness=harness, runs=tuple(runs))

    @property
    def passed(self) -> int:
        """Runs whose check succeeded."""
        return sum(1 for run in self.runs if run.passed)

    @property
    def crashes(self) -> int:
        """Runs that crashed or timed out."""
        return sum(1 for run in self.runs if run.crash)

    def total(self, field: str) -> float:
        """Sum of a numeric field across every run of the arm."""
        return float(sum(getattr(run, field) for run in self.runs))

    def median(self, field: str) -> float:
        """Median of a numeric field across every run of the arm."""
        values = [getattr(run, field) for run in self.runs]
        return float(statistics.median(values)) if values else 0.0

    def row(self) -> str:
        """One markdown table row for this arm."""
        interval = Interval(self.passed, len(self.runs)).render()
        return (
            f"| `{self.harness}` | {interval} | {self.crashes} | {self.total('turns'):.0f} | "
            f"{self.total('total_tokens'):,.0f} | {self.total('uncached_tokens'):,.0f} | "
            f"{self.total('usd'):.4f} | {self.median('wall_s'):.1f}s |"
        )


def load_runs(path: Path) -> list[Run]:
    """Decode one JSON object per line, skipping blank lines."""
    rows: list[Run] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.strip():
            rows.append(Run.model_validate(json.loads(raw)))
    return rows


def paired_delta(arms: dict[str, Arm], baseline: str) -> list[str]:
    """Per-harness paired comparison against the baseline over shared tasks."""
    base = {run.task: run for run in arms[baseline].runs} if baseline in arms else {}
    lines: list[str] = []
    for harness, arm in sorted(arms.items()):
        if harness == baseline or not base:
            continue
        shared = [run for run in arm.runs if run.task in base]
        if not shared:
            continue
        wins = sum(1 for run in shared if run.passed and not base[run.task].passed)
        losses = sum(1 for run in shared if not run.passed and base[run.task].passed)
        ratio = sum(run.total_tokens for run in shared) / max(
            1, sum(base[run.task].total_tokens for run in shared)
        )
        lines.append(
            f"- `{harness}` vs `{baseline}` on {len(shared)} shared task(s): "
            f"+{wins}/-{losses} pass, token ratio {ratio:.2f}x"
        )
    return lines


def render(arms: dict[str, Arm], baseline: str) -> str:
    """The full markdown report: one table row per arm, then paired deltas."""
    header = (
        "| Harness | Pass (Wilson 95%) | Crashes | Turns | Total Tok | Uncached In | USD"
        " | Med Wall |\n"
        "|---|---:|---:|---:|---:|---:|---:|---:|"
    )
    rows = [arm.row() for _name, arm in sorted(arms.items())]
    deltas = paired_delta(arms, baseline)
    parts = [header, *rows]
    if deltas:
        parts += ["", "## paired deltas", "", *deltas]
    return "\n".join(parts)


def summarise(runs: list[Run]) -> dict[str, Arm]:
    """Group runs by harness, keeping input order of first appearance."""
    grouped: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        grouped[run.harness].append(run)
    return {name: Arm.build(name, items) for name, items in grouped.items()}


def arguments() -> argparse.Namespace:
    """Parse the scorer's one positional file and the baseline arm name."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--baseline", default="phi")
    return ap.parse_args()


def main() -> int:
    """Score the fold and print its markdown report."""
    args = arguments()
    runs = load_runs(args.file)
    if not runs:
        print("no runs: nothing to score")
        return 1
    print(render(summarise(runs), args.baseline))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
