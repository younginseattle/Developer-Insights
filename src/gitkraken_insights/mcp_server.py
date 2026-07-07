"""MCP server exposing GitKraken-Insights-style metrics to an agent or IDE.

This is the whole point of the prototype: the same metrics the CLI prints
are reachable as tool calls, so a coding agent (or GitKraken itself) can
ask "what's this repo's review latency and agent-authorship share"
mid-conversation instead of a human running a report and pasting it in.

Run over stdio (the standard transport for local MCP clients):
    insights serve
    # or: python -m gitkraken_insights.mcp_server
"""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP

from .analysis import analyze_repo, cost_for_report, cost_report_to_dict, report_to_dict

mcp = FastMCP(
    "gitkraken-insights",
    instructions=(
        "Read-only Git/PR analytics. Given a public GitHub owner/repo, computes "
        "agent-authorship share, cycle time, review latency, rework and "
        "merge-conflict-signal rate, complexity-weighted diff size, and an "
        "illustrative cost-per-merged-PR. All metrics are heuristic "
        "approximations from PR/commit metadata, not measured ground truth — "
        "each tool's docstring notes what it approximates and how."
    ),
)


@mcp.tool()
def analyze_repository(
    owner: str,
    repo: str,
    since: Optional[str] = None,
    until: Optional[str] = None,
    limit: int = 50,
    github_token: Optional[str] = None,
) -> dict:
    """Analyze a public repo's merged PR history and return the full metrics report.

    Args:
        owner: GitHub org/user, e.g. "octocat".
        repo: Repository name, e.g. "Hello-World".
        since: ISO date/datetime; only PRs merged on or after this.
        until: ISO date/datetime; only PRs merged on or before this.
        limit: Max number of merged PRs to analyze (most recent first).
        github_token: Optional token to raise GitHub's rate limit; falls back
            to the GITHUB_TOKEN environment variable.

    Returns a dict with repo-level aggregates (agent_authorship_share,
    cycle_time_hours, review_latency_hours, rework_rate,
    merge_conflict_rate, complexity_weighted_size distributions) and a
    per_pr breakdown with evidence for each flagged signal.
    """
    report = analyze_repo(owner, repo, since=since, until=until, limit=limit, token=github_token)
    return report_to_dict(report)


@mcp.tool()
def list_agent_authored_prs(
    owner: str,
    repo: str,
    since: Optional[str] = None,
    until: Optional[str] = None,
    limit: int = 50,
    github_token: Optional[str] = None,
) -> dict:
    """List merged PRs flagged as agent-authored, with the evidence for each flag.

    Detection is heuristic: it matches PR author / commit author identity
    (login, name, email) and commit messages against known coding-agent and
    bot signatures (Copilot, Cursor, Claude, Devin, Dependabot, etc.) — see
    gitkraken_insights/config.py for the full pattern list. It will miss
    agents that commit under a plain human-looking identity with no
    Co-authored-by trailer.
    """
    report = analyze_repo(owner, repo, since=since, until=until, limit=limit, token=github_token)
    flagged = [m for m in report.per_pr if m.is_agent_authored]
    return {
        "owner": owner,
        "repo": repo,
        "total_merged_prs": report.total_merged_prs,
        "agent_authored_count": len(flagged),
        "agent_authorship_share": report.agent_authorship_share,
        "prs": [
            {
                "number": m.number,
                "title": m.title,
                "author_login": m.author_login,
                "evidence": m.agent_evidence,
            }
            for m in flagged
        ],
    }


@mcp.tool()
def get_pr_metrics(
    owner: str,
    repo: str,
    pr_number: int,
    limit: int = 200,
    github_token: Optional[str] = None,
) -> dict:
    """Return per-PR metrics for a single merged PR within the analyzed window.

    Note: this re-runs repo analysis (up to `limit` most recent merged PRs)
    and looks up `pr_number` within it, since the underlying collector
    fetches history in bulk rather than one PR at a time. Raise `limit` if
    the PR you want is older than the default window.
    """
    report = analyze_repo(owner, repo, limit=limit, token=github_token)
    for m in report.per_pr:
        if m.number == pr_number:
            from dataclasses import asdict

            return asdict(m)
    return {"error": f"PR #{pr_number} not found among the {report.total_merged_prs} most recently merged PRs analyzed (limit={limit})."}


@mcp.tool()
def estimate_cost_per_merged_pr(
    owner: str,
    repo: str,
    since: Optional[str] = None,
    until: Optional[str] = None,
    limit: int = 50,
    input_price_per_1k: Optional[float] = None,
    output_price_per_1k: Optional[float] = None,
    tokens_per_diff_line: Optional[float] = None,
    output_input_ratio: Optional[float] = None,
    fixed_tokens_per_pr: Optional[float] = None,
    github_token: Optional[str] = None,
) -> dict:
    """Estimate illustrative cost-per-merged-PR from token/price assumptions.

    Git history has no record of actual token spend, so this projects a
    cost from diff size: tokens ~= (additions + deletions) * tokens_per_diff_line
    + a fixed overhead per PR, unless `fixed_tokens_per_pr` is supplied (use
    that when you have real usage numbers from an agent's own logs instead
    of wanting the diff-size heuristic). Defaults live in
    gitkraken_insights/config.py and are meant to be overridden with your
    own pricing/usage assumptions.
    """
    report = analyze_repo(owner, repo, since=since, until=until, limit=limit, token=github_token)
    cost_report = cost_for_report(
        report,
        input_price_per_1k=input_price_per_1k,
        output_price_per_1k=output_price_per_1k,
        tokens_per_diff_line=tokens_per_diff_line,
        output_input_ratio=output_input_ratio,
        fixed_tokens_per_pr=fixed_tokens_per_pr,
    )
    return cost_report_to_dict(cost_report)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
