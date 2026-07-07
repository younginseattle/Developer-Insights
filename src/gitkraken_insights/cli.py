"""Command-line entry point: `insights analyze/agent-prs/cost/serve`."""

from __future__ import annotations

import json
import sys

import click

from .analysis import analyze_repo, cost_for_report, cost_report_to_dict, report_to_dict


def _echo_progress(message: str) -> None:
    click.echo(f"  ... {message}", err=True)


def _split_repo(repo_slug: str) -> tuple[str, str]:
    if "/" not in repo_slug:
        raise click.BadParameter("expected OWNER/REPO, e.g. octocat/Hello-World")
    owner, repo = repo_slug.split("/", 1)
    return owner, repo


@click.group()
def cli() -> None:
    """Prototype of GitKraken Insights: agent-authorship share, cycle time,
    review latency, rework/conflict rate, complexity-weighted diff size,
    and cost-per-merged-PR — computed read-only from a public repo's PR
    history."""


@cli.command()
@click.argument("repo_slug")
@click.option("--since", default=None, help="ISO date/datetime; only PRs merged on or after this.")
@click.option("--until", default=None, help="ISO date/datetime; only PRs merged on or before this.")
@click.option("--limit", default=50, show_default=True, help="Max merged PRs to analyze.")
@click.option("--token", default=None, help="GitHub token (defaults to $GITHUB_TOKEN); raises rate limits.")
@click.option("--no-cache", is_flag=True, help="Bypass the on-disk response cache.")
@click.option("--json", "as_json", is_flag=True, help="Print the full report as JSON.")
@click.option("--quiet", is_flag=True, help="Suppress progress output on stderr.")
def analyze(repo_slug, since, until, limit, token, no_cache, as_json, quiet) -> None:
    """Analyze OWNER/REPO's merged PR history and print the metrics report."""
    owner, repo = _split_repo(repo_slug)
    report = analyze_repo(
        owner,
        repo,
        since=since,
        until=until,
        limit=limit,
        token=token,
        use_cache=not no_cache,
        on_progress=None if quiet else _echo_progress,
    )

    if as_json:
        click.echo(json.dumps(report_to_dict(report), indent=2, default=str))
        return

    _print_summary(report)


@cli.command("agent-prs")
@click.argument("repo_slug")
@click.option("--since", default=None)
@click.option("--until", default=None)
@click.option("--limit", default=50, show_default=True)
@click.option("--token", default=None)
@click.option("--no-cache", is_flag=True)
@click.option("--quiet", is_flag=True)
def agent_prs(repo_slug, since, until, limit, token, no_cache, quiet) -> None:
    """List merged PRs flagged as agent-authored, with the evidence."""
    owner, repo = _split_repo(repo_slug)
    report = analyze_repo(
        owner,
        repo,
        since=since,
        until=until,
        limit=limit,
        token=token,
        use_cache=not no_cache,
        on_progress=None if quiet else _echo_progress,
    )

    flagged = [m for m in report.per_pr if m.is_agent_authored]
    if not flagged:
        click.echo("No PRs matched agent-authorship heuristics.")
        return

    click.echo(f"{len(flagged)}/{report.total_merged_prs} merged PRs flagged as agent-authored:\n")
    for m in flagged:
        click.echo(f"#{m.number} {m.title}  (author: {m.author_login})")
        for e in m.agent_evidence:
            click.echo(f"    - {e}")


@cli.command()
@click.argument("repo_slug")
@click.option("--since", default=None)
@click.option("--until", default=None)
@click.option("--limit", default=50, show_default=True)
@click.option("--token", default=None)
@click.option("--no-cache", is_flag=True)
@click.option("--input-price", "input_price_per_1k", type=float, default=None, help="USD per 1K input tokens.")
@click.option("--output-price", "output_price_per_1k", type=float, default=None, help="USD per 1K output tokens.")
@click.option("--tokens-per-diff-line", type=float, default=None, help="Heuristic tokens per changed line.")
@click.option("--output-input-ratio", type=float, default=None, help="Output tokens as a fraction of input.")
@click.option("--fixed-tokens-per-pr", type=float, default=None, help="Skip the diff-size heuristic; use a flat token count per PR.")
@click.option("--json", "as_json", is_flag=True)
@click.option("--quiet", is_flag=True)
def cost(
    repo_slug,
    since,
    until,
    limit,
    token,
    no_cache,
    input_price_per_1k,
    output_price_per_1k,
    tokens_per_diff_line,
    output_input_ratio,
    fixed_tokens_per_pr,
    as_json,
    quiet,
) -> None:
    """Estimate illustrative cost-per-merged-PR from diff-size/token assumptions."""
    owner, repo = _split_repo(repo_slug)
    report = analyze_repo(
        owner,
        repo,
        since=since,
        until=until,
        limit=limit,
        token=token,
        use_cache=not no_cache,
        on_progress=None if quiet else _echo_progress,
    )
    cost_report = cost_for_report(
        report,
        input_price_per_1k=input_price_per_1k,
        output_price_per_1k=output_price_per_1k,
        tokens_per_diff_line=tokens_per_diff_line,
        output_input_ratio=output_input_ratio,
        fixed_tokens_per_pr=fixed_tokens_per_pr,
    )

    if as_json:
        click.echo(json.dumps(cost_report_to_dict(cost_report), indent=2, default=str))
        return

    click.echo(f"\ncost estimate for {owner}/{repo} (illustrative — see README for assumptions)")
    click.echo(f"  merged PRs:            {cost_report.merged_pr_count}")
    click.echo(f"  total estimated cost:  ${cost_report.total_cost_usd:,.2f}")
    if cost_report.cost_per_merged_pr_usd is not None:
        click.echo(f"  cost per merged PR:    ${cost_report.cost_per_merged_pr_usd:,.2f}")
    a = cost_report.assumptions
    click.echo(
        "\n  assumptions: "
        f"input=${a.input_price_per_1k}/1K, output=${a.output_price_per_1k}/1K, "
        f"tokens/diff-line={a.tokens_per_diff_line}, output/input ratio={a.output_input_ratio}, "
        f"overhead/PR={a.overhead_tokens_per_pr}"
        + (f", fixed tokens/PR={a.fixed_tokens_per_pr}" if a.fixed_tokens_per_pr else "")
    )


@cli.command()
def serve() -> None:
    """Run the MCP server over stdio, for IDEs/agents to query these metrics directly."""
    from .mcp_server import main as mcp_main

    mcp_main()


def _print_summary(report) -> None:
    click.echo(f"\n{report.owner}/{report.repo} — {report.total_merged_prs} merged PRs analyzed\n")

    if report.total_merged_prs == 0:
        click.echo("No merged PRs found in range.")
        return

    def fmt_dist(label: str, dist, unit: str = "h") -> str:
        if dist.n == 0:
            return f"  {label}: n/a"
        return (
            f"  {label}: mean {dist.mean:.1f}{unit}  median {dist.median:.1f}{unit}  "
            f"p90 {dist.p90:.1f}{unit}  (n={dist.n})"
        )

    click.echo(
        f"agent authorship share:  {report.agent_authorship_share:.1%}  "
        f"({report.agent_authored_count}/{report.total_merged_prs})"
    )
    click.echo(fmt_dist("cycle time (first commit -> merge)", report.cycle_time_hours))
    click.echo(fmt_dist("review latency (open -> first review)", report.review_latency_hours))
    click.echo(
        f"  rework rate: {report.rework_rate:.1%}  "
        f"({report.prs_with_rework} PRs w/ commits after first review)"
    )
    click.echo(
        f"  merge-conflict signal rate: {report.merge_conflict_rate:.1%}  "
        f"({report.prs_with_conflict_signal} PRs, commit-message heuristic — see README)"
    )
    click.echo(fmt_dist("complexity-weighted diff size", report.complexity_weighted_size, unit=" pts"))
    click.echo(f"  total additions/deletions: +{report.total_additions}/-{report.total_deletions}")


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
