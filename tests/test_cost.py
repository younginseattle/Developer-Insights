from conftest import make_file, make_pr

from gitkraken_insights import metrics
from gitkraken_insights.cost import CostAssumptions, estimate_pr_cost, estimate_repo_cost


def test_estimate_pr_cost_scales_with_diff_size():
    small = make_pr(number=1, files=[make_file(additions=10, deletions=0)])
    large = make_pr(number=2, files=[make_file(additions=1000, deletions=0)])
    assumptions = CostAssumptions(overhead_tokens_per_pr=0)

    small_cost = estimate_pr_cost(metrics.compute_pr_metrics(small), assumptions)
    large_cost = estimate_pr_cost(metrics.compute_pr_metrics(large), assumptions)

    assert large_cost.cost_usd > small_cost.cost_usd
    assert large_cost.total_tokens == large_cost.input_tokens + large_cost.output_tokens


def test_fixed_tokens_per_pr_overrides_diff_heuristic():
    pr = make_pr(files=[make_file(additions=1_000_000, deletions=0)])
    assumptions = CostAssumptions(fixed_tokens_per_pr=1000, output_input_ratio=0.0)
    cost = estimate_pr_cost(metrics.compute_pr_metrics(pr), assumptions)
    assert cost.total_tokens == 1000


def test_cost_per_merged_pr_is_total_over_count():
    prs = [make_pr(number=i, files=[make_file(additions=100, deletions=0)]) for i in range(1, 4)]
    report = metrics.summarize("acme", "widgets", prs)
    cost_report = estimate_repo_cost(report, CostAssumptions())
    assert cost_report.merged_pr_count == 3
    assert cost_report.cost_per_merged_pr_usd == cost_report.total_cost_usd / 3


def test_cost_report_none_when_no_merged_prs():
    report = metrics.summarize("acme", "widgets", [])
    cost_report = estimate_repo_cost(report, CostAssumptions())
    assert cost_report.cost_per_merged_pr_usd is None
