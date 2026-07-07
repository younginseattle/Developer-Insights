"""Service layer shared by the CLI and the MCP server.

Both entry points should do nothing but parse arguments, call into here,
and format the result — so the metrics logic is exercised identically
whether it's invoked from a terminal or from an agent's MCP client.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Optional

from .cost import CostAssumptions, CostReport, estimate_repo_cost
from .collectors import ProgressCallback, collect_merged_pull_requests
from .github_client import GitHubClient
from .metrics import RepoReport, summarize


def parse_date(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(value)


def analyze_repo(
    owner: str,
    repo: str,
    since: Optional[str] = None,
    until: Optional[str] = None,
    limit: Optional[int] = None,
    token: Optional[str] = None,
    use_cache: bool = True,
    on_progress: Optional[ProgressCallback] = None,
) -> RepoReport:
    from .cache import DiskCache, NullCache

    client = GitHubClient(token=token, cache=DiskCache() if use_cache else NullCache())
    prs = collect_merged_pull_requests(
        client,
        owner,
        repo,
        since=parse_date(since),
        until=parse_date(until),
        limit=limit,
        on_progress=on_progress,
    )
    return summarize(owner, repo, prs)


def cost_for_report(
    report: RepoReport,
    input_price_per_1k: Optional[float] = None,
    output_price_per_1k: Optional[float] = None,
    tokens_per_diff_line: Optional[float] = None,
    output_input_ratio: Optional[float] = None,
    fixed_tokens_per_pr: Optional[float] = None,
) -> CostReport:
    kwargs = {}
    if input_price_per_1k is not None:
        kwargs["input_price_per_1k"] = input_price_per_1k
    if output_price_per_1k is not None:
        kwargs["output_price_per_1k"] = output_price_per_1k
    if tokens_per_diff_line is not None:
        kwargs["tokens_per_diff_line"] = tokens_per_diff_line
    if output_input_ratio is not None:
        kwargs["output_input_ratio"] = output_input_ratio
    if fixed_tokens_per_pr is not None:
        kwargs["fixed_tokens_per_pr"] = fixed_tokens_per_pr
    assumptions = CostAssumptions(**kwargs)
    return estimate_repo_cost(report, assumptions)


def report_to_dict(report: RepoReport) -> dict:
    return asdict(report)


def cost_report_to_dict(cost_report: CostReport) -> dict:
    return asdict(cost_report)
