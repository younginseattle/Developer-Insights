import json
from pathlib import Path

from gitkraken_insights import metrics
from gitkraken_insights.config import classify_file
from gitkraken_insights.models import Commit, FileChange, PullRequest, Review

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "sample_pr.json").read_text())


def _load_pr() -> PullRequest:
    pr = PullRequest.from_api(FIXTURE["pull_request"])
    pr.commits = [Commit.from_api(c) for c in FIXTURE["commits"]]
    pr.reviews = [Review.from_api(r) for r in FIXTURE["reviews"]]
    pr.files = [FileChange.from_api(f) for f in FIXTURE["files"]]
    return pr


def test_pull_request_from_api_parses_core_fields():
    pr = PullRequest.from_api(FIXTURE["pull_request"])
    assert pr.number == 42
    assert pr.author_login == "alice"
    assert pr.is_merged
    assert pr.additions == 120


def test_full_fixture_end_to_end_metrics():
    pr = _load_pr()
    m = metrics.compute_pr_metrics(pr)

    assert m.cycle_time_hours == pytest_approx_hours(pr.merged_at, pr.first_commit_at)
    assert m.review_latency_hours == 9.0  # 09:00 open -> 18:00 first review
    assert m.commits_after_first_review == 1  # second commit lands after the CHANGES_REQUESTED review
    assert m.review_rounds == 2
    assert not m.is_agent_authored
    assert not m.likely_merge_conflict


def pytest_approx_hours(later, earlier):
    return (later - earlier).total_seconds() / 3600.0


def test_classify_file_categories():
    assert classify_file("package-lock.json") == "lockfile"
    assert classify_file("src/app.py") == "code"
    assert classify_file("tests/test_app.py") == "test"
    assert classify_file("README.md") == "docs"
    assert classify_file("dist/bundle.min.js") == "generated"
    assert classify_file("config.yaml") == "config"
