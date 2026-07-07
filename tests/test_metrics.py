from conftest import make_commit, make_file, make_pr, make_review

from gitkraken_insights import metrics


def test_cycle_time_hours_measures_first_commit_to_merge():
    pr = make_pr(created_at="2024-01-01T00:00:00Z", merged_at="2024-01-03T00:00:00Z",
                 commits=[make_commit(authored_at="2024-01-01T06:00:00Z")])
    assert metrics.cycle_time_hours(pr) == 42.0


def test_cycle_time_hours_none_without_commits():
    pr = make_pr(commits=[make_commit(authored_at=None)])
    assert metrics.cycle_time_hours(pr) is None


def test_review_latency_measures_open_to_first_review():
    pr = make_pr(
        created_at="2024-01-01T00:00:00Z",
        reviews=[make_review(submitted_at="2024-01-01T05:00:00Z"), make_review(submitted_at="2024-01-02T00:00:00Z")],
    )
    assert metrics.review_latency_hours(pr) == 5.0


def test_review_latency_none_without_reviews():
    pr = make_pr(reviews=[])
    assert metrics.review_latency_hours(pr) is None


def test_agent_authorship_flags_bot_login():
    pr = make_pr(commits=[make_commit(author_login="dependabot[bot]", author_name="dependabot[bot]")])
    signal = metrics.detect_agent_authorship(pr)
    assert signal.is_agent
    assert signal.evidence


def test_agent_authorship_flags_co_authored_by_trailer():
    pr = make_pr(commits=[make_commit(
        author_login="alice", author_name="Alice",
        message="Fix flaky test\n\nCo-authored-by: Claude <noreply@anthropic.com>",
    )])
    signal = metrics.detect_agent_authorship(pr)
    assert signal.is_agent


def test_agent_authorship_does_not_flag_plain_human_commit():
    pr = make_pr(commits=[make_commit(author_login="alice", author_name="Alice Smith", message="Fix flaky test")])
    signal = metrics.detect_agent_authorship(pr)
    assert not signal.is_agent
    assert signal.evidence == []


def test_rework_signal_counts_commits_after_first_review():
    pr = make_pr(
        reviews=[make_review(submitted_at="2024-01-01T12:00:00Z", state="CHANGES_REQUESTED")],
        commits=[
            make_commit(sha="a", authored_at="2024-01-01T00:00:00Z"),
            make_commit(sha="b", authored_at="2024-01-01T18:00:00Z"),
            make_commit(sha="c", authored_at="2024-01-02T00:00:00Z"),
        ],
    )
    signal = metrics.rework_signal(pr)
    assert signal.commits_after_first_review == 2
    assert signal.changes_requested_rounds == 1


def test_rework_signal_zero_without_review():
    pr = make_pr(reviews=[])
    signal = metrics.rework_signal(pr)
    assert signal.commits_after_first_review == 0


def test_conflict_signal_detects_resolution_commit_message():
    pr = make_pr(commits=[make_commit(message="Merge branch 'main' and resolve conflicts in app.py")])
    signal = metrics.conflict_signal(pr)
    assert signal.likely_conflict
    assert signal.evidence


def test_conflict_signal_clean_for_normal_commit():
    pr = make_pr(commits=[make_commit(message="Add retry logic")])
    signal = metrics.conflict_signal(pr)
    assert not signal.likely_conflict


def test_complexity_weighted_size_weights_by_category():
    pr = make_pr(files=[
        make_file(filename="src/app.py", additions=100, deletions=0),
        make_file(filename="package-lock.json", additions=1000, deletions=0),
        make_file(filename="README.md", additions=50, deletions=0),
    ])
    score = metrics.complexity_weighted_size(pr)
    # code: 100*1.0=100, lockfile: 1000*0.05=50, docs: 50*0.2=10
    assert score == 160.0


def test_summarize_aggregates_across_prs():
    prs = [
        make_pr(number=1, commits=[make_commit(author_login="dependabot[bot]", authored_at="2024-01-01T00:00:00Z")],
                created_at="2024-01-01T00:00:00Z", merged_at="2024-01-02T00:00:00Z"),
        make_pr(number=2, commits=[make_commit(author_login="alice", authored_at="2024-01-01T00:00:00Z")],
                created_at="2024-01-01T00:00:00Z", merged_at="2024-01-04T00:00:00Z"),
    ]
    report = metrics.summarize("acme", "widgets", prs)
    assert report.total_merged_prs == 2
    assert report.agent_authored_count == 1
    assert report.agent_authorship_share == 0.5
    assert report.cycle_time_hours.n == 2


def test_summarize_handles_empty_pr_list():
    report = metrics.summarize("acme", "widgets", [])
    assert report.total_merged_prs == 0
    assert report.agent_authorship_share is None
    assert report.cycle_time_hours.n == 0
