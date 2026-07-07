"""Computes the GitKraken-Insights-shaped metrics from collected PR data.

Every function here is a pure transform: PullRequest (or list thereof) in,
a small dataclass or number out. No network calls, no I/O — which is what
makes this module testable against fixtures instead of a live repo.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Optional

from .config import (
    COMPLEXITY_WEIGHTS,
    classify_file,
    matches_agent_identity,
    matches_agent_message,
)
from .models import PullRequest

_CONFLICT_MESSAGE_RE = re.compile(
    r"merge conflict|resolve conflict|fix(?:ed|ing)? conflict|conflict(s)? in ", re.IGNORECASE
)


@dataclass
class AgentSignal:
    is_agent: bool
    evidence: list[str] = field(default_factory=list)


@dataclass
class ReworkSignal:
    commits_after_first_review: int
    review_rounds: int
    changes_requested_rounds: int


@dataclass
class ConflictSignal:
    likely_conflict: bool
    evidence: list[str] = field(default_factory=list)


@dataclass
class PRMetrics:
    number: int
    title: str
    author_login: Optional[str]
    is_agent_authored: bool
    agent_evidence: list[str]
    cycle_time_hours: Optional[float]
    review_latency_hours: Optional[float]
    commits_after_first_review: int
    review_rounds: int
    likely_merge_conflict: bool
    conflict_evidence: list[str]
    complexity_weighted_size: float
    additions: int
    deletions: int
    changed_files: int


@dataclass
class Distribution:
    mean: Optional[float]
    median: Optional[float]
    p90: Optional[float]
    n: int


@dataclass
class RepoReport:
    owner: str
    repo: str
    total_merged_prs: int
    agent_authored_count: int
    agent_authorship_share: Optional[float]
    cycle_time_hours: Distribution
    review_latency_hours: Distribution
    rework_rate: Optional[float]
    prs_with_rework: int
    merge_conflict_rate: Optional[float]
    prs_with_conflict_signal: int
    complexity_weighted_size: Distribution
    total_additions: int
    total_deletions: int
    per_pr: list[PRMetrics]


def detect_agent_authorship(pr: PullRequest) -> AgentSignal:
    evidence: list[str] = []

    if pr.author_login and matches_agent_identity(pr.author_login):
        evidence.append(f"PR author login '{pr.author_login}' matches agent identity pattern")

    for commit in pr.commits:
        if matches_agent_identity(commit.author_login or "", commit.author_name, commit.author_email):
            evidence.append(f"commit {commit.sha[:8]} author identity matches agent pattern")
        if matches_agent_message(commit.message):
            evidence.append(f"commit {commit.sha[:8]} message references an agent")

    return AgentSignal(is_agent=bool(evidence), evidence=evidence)


def cycle_time_hours(pr: PullRequest) -> Optional[float]:
    """Hours from the first commit authored on the PR to merge."""
    first_commit = pr.first_commit_at
    if not first_commit or not pr.merged_at:
        return None
    delta = pr.merged_at - first_commit
    return max(delta.total_seconds() / 3600.0, 0.0)


def review_latency_hours(pr: PullRequest) -> Optional[float]:
    """Hours from PR open to the first submitted review."""
    first_review = pr.first_review_at
    if not first_review or not pr.created_at:
        return None
    delta = first_review - pr.created_at
    return max(delta.total_seconds() / 3600.0, 0.0)


def rework_signal(pr: PullRequest) -> ReworkSignal:
    """Approximates rework via commits pushed after the first review, and
    review rounds. GitHub's API doesn't expose historical push events on a
    closed PR, so "commits after first review" is inferred by comparing
    commit-authored timestamps to the first review's submitted timestamp."""
    first_review = pr.first_review_at
    commits_after = 0
    if first_review:
        commits_after = sum(
            1 for c in pr.commits if c.authored_at and c.authored_at > first_review
        )
    review_rounds = len({r.submitted_at for r in pr.reviews if r.submitted_at})
    changes_requested = sum(1 for r in pr.reviews if r.state == "CHANGES_REQUESTED")
    return ReworkSignal(
        commits_after_first_review=commits_after,
        review_rounds=review_rounds,
        changes_requested_rounds=changes_requested,
    )


def conflict_signal(pr: PullRequest) -> ConflictSignal:
    """Best-effort merge-conflict detection from commit message language.

    GitHub does not retain a history of "this PR had a conflict" once it's
    merged/closed, so this only catches conflicts that left a textual trace
    (a manual resolution commit) — it will under-count silent
    rebase-and-force-push resolutions.
    """
    evidence = [
        f"commit {c.sha[:8]} message: {c.message.splitlines()[0][:80]!r}"
        for c in pr.commits
        if _CONFLICT_MESSAGE_RE.search(c.message)
    ]
    return ConflictSignal(likely_conflict=bool(evidence), evidence=evidence)


def complexity_weighted_size(pr: PullRequest) -> float:
    """Diff size weighted by file category, so a lockfile bump doesn't count
    the same as a hand-written source change of the same line count."""
    total = 0.0
    for f in pr.files:
        category = classify_file(f.filename)
        weight = COMPLEXITY_WEIGHTS.get(category, COMPLEXITY_WEIGHTS["config"])
        total += weight * (f.additions + f.deletions)
    return total


def compute_pr_metrics(pr: PullRequest) -> PRMetrics:
    agent = detect_agent_authorship(pr)
    rework = rework_signal(pr)
    conflict = conflict_signal(pr)
    return PRMetrics(
        number=pr.number,
        title=pr.title,
        author_login=pr.author_login,
        is_agent_authored=agent.is_agent,
        agent_evidence=agent.evidence,
        cycle_time_hours=cycle_time_hours(pr),
        review_latency_hours=review_latency_hours(pr),
        commits_after_first_review=rework.commits_after_first_review,
        review_rounds=rework.review_rounds,
        likely_merge_conflict=conflict.likely_conflict,
        conflict_evidence=conflict.evidence,
        complexity_weighted_size=complexity_weighted_size(pr),
        additions=pr.additions,
        deletions=pr.deletions,
        changed_files=pr.changed_files,
    )


def _distribution(values: list[float]) -> Distribution:
    if not values:
        return Distribution(mean=None, median=None, p90=None, n=0)
    ordered = sorted(values)
    mean = statistics.fmean(ordered)
    median = statistics.median(ordered)
    p90_index = min(len(ordered) - 1, max(0, int(round(0.9 * (len(ordered) - 1)))))
    p90 = ordered[p90_index]
    return Distribution(mean=mean, median=median, p90=p90, n=len(ordered))


def summarize(owner: str, repo: str, prs: list[PullRequest]) -> RepoReport:
    per_pr = [compute_pr_metrics(pr) for pr in prs]

    total = len(per_pr)
    agent_count = sum(1 for m in per_pr if m.is_agent_authored)
    rework_count = sum(1 for m in per_pr if m.commits_after_first_review > 0)
    conflict_count = sum(1 for m in per_pr if m.likely_merge_conflict)

    cycle_times = [m.cycle_time_hours for m in per_pr if m.cycle_time_hours is not None]
    review_latencies = [m.review_latency_hours for m in per_pr if m.review_latency_hours is not None]
    complexities = [m.complexity_weighted_size for m in per_pr]

    return RepoReport(
        owner=owner,
        repo=repo,
        total_merged_prs=total,
        agent_authored_count=agent_count,
        agent_authorship_share=(agent_count / total) if total else None,
        cycle_time_hours=_distribution(cycle_times),
        review_latency_hours=_distribution(review_latencies),
        rework_rate=(rework_count / total) if total else None,
        prs_with_rework=rework_count,
        merge_conflict_rate=(conflict_count / total) if total else None,
        prs_with_conflict_signal=conflict_count,
        complexity_weighted_size=_distribution(complexities),
        total_additions=sum(m.additions for m in per_pr),
        total_deletions=sum(m.deletions for m in per_pr),
        per_pr=per_pr,
    )
