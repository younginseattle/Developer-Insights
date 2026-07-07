import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from gitkraken_insights.models import Commit, FileChange, PullRequest, Review  # noqa: E402


def dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def make_commit(sha="abc12345", author_login="alice", author_name="Alice", author_email="alice@example.com",
                 authored_at="2024-01-01T00:00:00Z", message="fix bug"):
    return Commit(
        sha=sha,
        author_login=author_login,
        author_name=author_name,
        author_email=author_email,
        authored_at=dt(authored_at) if authored_at else None,
        message=message,
    )


def make_review(submitted_at="2024-01-01T12:00:00Z", state="APPROVED", author_login="bob"):
    return Review(
        submitted_at=dt(submitted_at) if submitted_at else None,
        state=state,
        author_login=author_login,
    )


def make_file(filename="src/app.py", additions=10, deletions=2, status="modified"):
    return FileChange(
        filename=filename,
        additions=additions,
        deletions=deletions,
        changes=additions + deletions,
        status=status,
    )


def make_pr(
    number=1,
    title="Add feature",
    author_login="alice",
    created_at="2024-01-01T00:00:00Z",
    merged_at="2024-01-02T00:00:00Z",
    closed_at="2024-01-02T00:00:00Z",
    state="closed",
    commits=None,
    reviews=None,
    files=None,
):
    files = files if files is not None else [make_file()]
    return PullRequest(
        number=number,
        title=title,
        author_login=author_login,
        created_at=dt(created_at) if created_at else None,
        merged_at=dt(merged_at) if merged_at else None,
        closed_at=dt(closed_at) if closed_at else None,
        state=state,
        additions=sum(f.additions for f in files),
        deletions=sum(f.deletions for f in files),
        changed_files=len(files),
        commits=commits if commits is not None else [make_commit()],
        reviews=reviews if reviews is not None else [make_review()],
        files=files,
    )
