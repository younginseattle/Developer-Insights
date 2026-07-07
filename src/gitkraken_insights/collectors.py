"""Fetches merged PR history for a repo and assembles PullRequest models.

This is the only module that decides *which* PRs make it into a report.
Everything downstream (metrics, cost) operates on the resulting
list[PullRequest] and doesn't know about the GitHub API at all.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from .github_client import GitHubClient
from .models import Commit, FileChange, PullRequest, Review

ProgressCallback = Callable[[str], None]


def collect_merged_pull_requests(
    client: GitHubClient,
    owner: str,
    repo: str,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
    limit: Optional[int] = None,
    max_pages: int = 20,
    on_progress: Optional[ProgressCallback] = None,
) -> list[PullRequest]:
    """Fetch merged PRs for owner/repo, newest first, with commits/reviews/files.

    since/until filter on merged_at. PRs are listed by most-recently-created
    first; we stop once a page is entirely older than `since` (an
    approximation, since created_at and merged_at can diverge for long-lived
    PRs) or once `limit` merged PRs have been collected.
    """
    collected: list[PullRequest] = []
    page = 1

    while page <= max_pages:
        if on_progress:
            on_progress(f"listing closed PRs, page {page}")
        raw_page = client.get_json(
            f"/repos/{owner}/{repo}/pulls",
            params={"state": "closed", "sort": "created", "direction": "desc", "page": page, "per_page": 100},
        )
        if not raw_page:
            break

        page_prs = [PullRequest.from_api(raw) for raw in raw_page]
        page_has_candidate = False
        for pr in page_prs:
            if not pr.is_merged:
                continue
            if since and pr.merged_at and pr.merged_at < since:
                continue
            if until and pr.merged_at and pr.merged_at > until:
                continue
            page_has_candidate = True
            collected.append(pr)
            if limit and len(collected) >= limit:
                break

        if limit and len(collected) >= limit:
            break

        oldest_created = min((pr.created_at for pr in page_prs if pr.created_at), default=None)
        if since and oldest_created and oldest_created < since and not page_has_candidate:
            break

        page += 1

    for pr in collected:
        if on_progress:
            on_progress(f"fetching detail for PR #{pr.number}")
        _hydrate_pr(client, owner, repo, pr)

    return collected


def _hydrate_pr(client: GitHubClient, owner: str, repo: str, pr: PullRequest) -> None:
    commits_raw = client.get_paginated(f"/repos/{owner}/{repo}/pulls/{pr.number}/commits")
    pr.commits = [Commit.from_api(c) for c in commits_raw]

    reviews_raw = client.get_paginated(f"/repos/{owner}/{repo}/pulls/{pr.number}/reviews")
    pr.reviews = [Review.from_api(r) for r in reviews_raw]

    files_raw = client.get_paginated(f"/repos/{owner}/{repo}/pulls/{pr.number}/files")
    pr.files = [FileChange.from_api(f) for f in files_raw]
