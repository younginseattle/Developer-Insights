# Developer Insights

A small, read-only prototype of [GitKraken Insights](https://www.gitkraken.com/), built to test one
thesis: **individual velocity is up, throughput isn't — and the gap hides in review, merge, and
debugging, not in how fast code gets typed.** Point it at any public GitHub repo's PR history and it
computes the metrics that make that gap visible, then exposes them two ways: a CLI for a human, and
an MCP server for an agent or IDE to query directly.

## What it measures

| Metric | What it approximates | How |
|---|---|---|
| **Agent authorship share** | Fraction of merged PRs touched by a coding agent/bot | Matches PR/commit author identity and commit messages against known agent/bot signatures (Copilot, Cursor, Claude, Devin, Dependabot, etc.) — see `config.py` |
| **Cycle time** | First commit to merged PR | `merged_at - min(commit.authored_at)` |
| **Review latency** | Time to first human signal | `first_review.submitted_at - pr.created_at` |
| **Rework rate** | Churn caused by review feedback | Commits authored after the first review; count of `CHANGES_REQUESTED` rounds |
| **Merge-conflict signal rate** | Conflicts that cost real time to resolve | Commit-message heuristic (`resolve conflict`, `fix conflicts`, ...) — best-effort, undercounts silent rebases |
| **Complexity-weighted diff size** | "How much did this diff actually cost to review" | Changed lines weighted by file category — code 1.0x, test 0.5x, config 0.35x, docs 0.2x, generated/lockfiles ~0.05–0.1x |
| **Cost per merged PR** | Illustrative AI spend per unit of shipped output | `(diff-derived token estimate) x (your price assumptions)`, or a flat tokens-per-PR override if you have real usage numbers |

Every one of these is a heuristic derived from Git/GitHub metadata, not ground truth — the point is to
make the *shape* of the leakage visible and cheap to query, not to replace an instrumented pipeline.
Each function's docstring says exactly what it approximates and where it will be wrong.

## Architecture

```
src/gitkraken_insights/
  github_client.py   read-only GitHub REST client (auth, pagination, rate-limit backoff, disk cache)
  collectors.py       fetches merged PRs + their commits/reviews/files
  models.py            thin dataclasses parsed once from raw API JSON
  config.py            agent-signature patterns, complexity weights — the judgment calls, isolated
  metrics.py           pure functions: PullRequest(s) in, metrics out. No I/O, fully unit-testable
  cost.py               token/cost assumptions -> illustrative cost-per-merged-PR
  analysis.py           service layer shared by the CLI and the MCP server
  cli.py                `insights analyze / agent-prs / cost / serve`
  mcp_server.py         same metrics, exposed as MCP tools over stdio
```

The CLI and the MCP server are two thin front ends over the same `analysis.py` service layer — an
agent asking "what's this repo's review latency" gets the identical computation a human gets from the
terminal.

## Install

```bash
pip install -e .
```

Set `GITHUB_TOKEN` (a plain public-repo read token is enough) to avoid GitHub's low unauthenticated
rate limit:

```bash
export GITHUB_TOKEN=ghp_...
```

## CLI usage

```bash
# Full metrics report for the last 50 merged PRs
insights analyze octocat/Hello-World

# Same, as JSON (for piping into another tool)
insights analyze octocat/Hello-World --json --limit 100

# Only PRs merged in a date range
insights analyze octocat/Hello-World --since 2024-01-01 --until 2024-06-01

# Which merged PRs look agent-authored, and why
insights agent-prs octocat/Hello-World

# Illustrative cost-per-merged-PR under your own pricing assumptions
insights cost octocat/Hello-World --input-price 0.003 --output-price 0.015

# Use a measured tokens-per-PR figure instead of the diff-size heuristic
insights cost octocat/Hello-World --fixed-tokens-per-pr 45000
```

Responses are cached on disk under `.cache/gitkraken_insights/` (6h TTL) so re-running against the
same repo/PRs while iterating doesn't re-burn API calls. Pass `--no-cache` to bypass it.

## MCP server usage

```bash
insights serve
# equivalently: python -m gitkraken_insights.mcp_server
```

This runs the server over stdio — the standard transport for local MCP clients (Claude Code, Claude
Desktop, most IDE integrations). Point a client at it, e.g. in `.mcp.json`:

```json
{
  "mcpServers": {
    "gitkraken-insights": {
      "command": "insights",
      "args": ["serve"],
      "env": { "GITHUB_TOKEN": "ghp_..." }
    }
  }
}
```

Exposed tools:

- `analyze_repository(owner, repo, since?, until?, limit?, github_token?)` — full metrics report
- `list_agent_authored_prs(owner, repo, ...)` — flagged PRs with evidence
- `get_pr_metrics(owner, repo, pr_number, limit?, github_token?)` — single-PR breakdown
- `estimate_cost_per_merged_pr(owner, repo, ..., input_price_per_1k?, output_price_per_1k?, tokens_per_diff_line?, output_input_ratio?, fixed_tokens_per_pr?)` — cost estimate

This is the design choice that matters most here: the metrics aren't just a report a human pulls —
they're a tool an agent can call mid-task ("is this repo's review latency trending up before I open
another PR against it?"), which is GitKraken's own stated agent-as-customer persona, not an
afterthought bolted onto a dashboard.

## Testing

```bash
pip install -e ".[dev]"
pytest
```

All 21 tests run against fixtures and constructed `PullRequest` objects — no network access or
GitHub token required. `tests/fixtures/sample_pr.json` mirrors real GitHub API response shapes so the
`from_api` parsing layer is covered too, not just the metrics math.

## Known limitations (by design, given the scope)

- **Read-only, one repo at a time.** No writes, no cross-repo aggregation, no persistence beyond the
  response cache.
- **Agent-authorship detection is signature-based.** An agent committing under an unremarkable human
  identity with no `Co-authored-by` trailer will not be flagged. Patterns live in `config.py` and are
  meant to be extended, not treated as exhaustive.
- **Merge-conflict rate is a lower bound.** GitHub doesn't retain "this PR had a conflict" once
  merged; only conflicts that left a textual trace in a resolution commit are counted.
- **Cost-per-merged-PR is illustrative.** Git history has no record of actual token spend — this
  projects a cost from diff size under assumptions you supply. Swap in real usage numbers via
  `--fixed-tokens-per-pr` the moment you have them.
