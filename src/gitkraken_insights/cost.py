"""Illustrative cost-per-merged-PR estimation.

Git/PR history has no record of actual model token usage, so this is
explicitly an estimate built from assumptions the caller supplies (or
sensible defaults): a token-price pair, and a rule for turning diff size
into a token count. Swap in your own tokens-per-PR figures from an
observability pipeline and this becomes a real number instead of a guess;
until then, treat it as "what would this fleet's diff volume cost if it
were AI-authored at these rates."
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .config import (
    DEFAULT_INPUT_PRICE_PER_1K,
    DEFAULT_OUTPUT_INPUT_RATIO,
    DEFAULT_OUTPUT_PRICE_PER_1K,
    DEFAULT_OVERHEAD_TOKENS_PER_PR,
    DEFAULT_TOKENS_PER_DIFF_LINE,
)
from .metrics import PRMetrics, RepoReport


@dataclass
class CostAssumptions:
    input_price_per_1k: float = DEFAULT_INPUT_PRICE_PER_1K
    output_price_per_1k: float = DEFAULT_OUTPUT_PRICE_PER_1K
    tokens_per_diff_line: float = DEFAULT_TOKENS_PER_DIFF_LINE
    output_input_ratio: float = DEFAULT_OUTPUT_INPUT_RATIO
    overhead_tokens_per_pr: float = DEFAULT_OVERHEAD_TOKENS_PER_PR
    fixed_tokens_per_pr: Optional[float] = None
    """If set, overrides diff-size-based token estimation with a flat
    per-PR token count (use this when you have a measured average from an
    agent's own usage logs instead of wanting a diff-size heuristic)."""


@dataclass
class PRCost:
    number: int
    input_tokens: float
    output_tokens: float
    total_tokens: float
    cost_usd: float


@dataclass
class CostReport:
    assumptions: CostAssumptions
    total_cost_usd: float
    merged_pr_count: int
    cost_per_merged_pr_usd: Optional[float]
    per_pr: list[PRCost]


def _estimate_tokens_for_pr(pr: PRMetrics, assumptions: CostAssumptions) -> tuple[float, float]:
    if assumptions.fixed_tokens_per_pr is not None:
        input_tokens = assumptions.fixed_tokens_per_pr / (1 + assumptions.output_input_ratio)
    else:
        diff_lines = pr.additions + pr.deletions
        input_tokens = diff_lines * assumptions.tokens_per_diff_line + assumptions.overhead_tokens_per_pr
    output_tokens = input_tokens * assumptions.output_input_ratio
    return input_tokens, output_tokens


def estimate_pr_cost(pr: PRMetrics, assumptions: CostAssumptions) -> PRCost:
    input_tokens, output_tokens = _estimate_tokens_for_pr(pr, assumptions)
    cost = (
        input_tokens / 1000.0 * assumptions.input_price_per_1k
        + output_tokens / 1000.0 * assumptions.output_price_per_1k
    )
    return PRCost(
        number=pr.number,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        cost_usd=cost,
    )


def estimate_repo_cost(report: RepoReport, assumptions: CostAssumptions) -> CostReport:
    per_pr = [estimate_pr_cost(m, assumptions) for m in report.per_pr]
    total_cost = sum(c.cost_usd for c in per_pr)
    merged_count = report.total_merged_prs
    return CostReport(
        assumptions=assumptions,
        total_cost_usd=total_cost,
        merged_pr_count=merged_count,
        cost_per_merged_pr_usd=(total_cost / merged_count) if merged_count else None,
        per_pr=per_pr,
    )
