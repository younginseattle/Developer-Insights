"""Data models for the subset of GitHub history this tool reads.

These are intentionally thin: they hold exactly the fields the metrics
engine needs, parsed once from raw GitHub REST JSON so the rest of the
codebase never touches dicts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Commit:
    sha: str
    author_login: Optional[str]
    author_name: str
    author_email: str
    authored_at: Optional[datetime]
    message: str

    @classmethod
    def from_api(cls, data: dict) -> "Commit":
        commit = data.get("commit", {})
        author = commit.get("author", {}) or {}
        gh_author = data.get("author") or {}
        return cls(
            sha=data.get("sha", ""),
            author_login=gh_author.get("login"),
            author_name=author.get("name", ""),
            author_email=author.get("email", ""),
            authored_at=_parse_dt(author.get("date")),
            message=commit.get("message", ""),
        )


@dataclass
class Review:
    submitted_at: Optional[datetime]
    state: str
    author_login: Optional[str]

    @classmethod
    def from_api(cls, data: dict) -> "Review":
        user = data.get("user") or {}
        return cls(
            submitted_at=_parse_dt(data.get("submitted_at")),
            state=data.get("state", ""),
            author_login=user.get("login"),
        )


@dataclass
class FileChange:
    filename: str
    additions: int
    deletions: int
    changes: int
    status: str

    @classmethod
    def from_api(cls, data: dict) -> "FileChange":
        return cls(
            filename=data.get("filename", ""),
            additions=data.get("additions", 0),
            deletions=data.get("deletions", 0),
            changes=data.get("changes", 0),
            status=data.get("status", ""),
        )


@dataclass
class PullRequest:
    number: int
    title: str
    author_login: Optional[str]
    created_at: Optional[datetime]
    merged_at: Optional[datetime]
    closed_at: Optional[datetime]
    state: str
    additions: int = 0
    deletions: int = 0
    changed_files: int = 0
    commits: list[Commit] = field(default_factory=list)
    reviews: list[Review] = field(default_factory=list)
    files: list[FileChange] = field(default_factory=list)

    @classmethod
    def from_api(cls, data: dict) -> "PullRequest":
        user = data.get("user") or {}
        return cls(
            number=data.get("number", 0),
            title=data.get("title", ""),
            author_login=user.get("login"),
            created_at=_parse_dt(data.get("created_at")),
            merged_at=_parse_dt(data.get("merged_at")),
            closed_at=_parse_dt(data.get("closed_at")),
            state=data.get("state", ""),
            additions=data.get("additions", 0),
            deletions=data.get("deletions", 0),
            changed_files=data.get("changed_files", 0),
        )

    @property
    def is_merged(self) -> bool:
        return self.merged_at is not None

    @property
    def first_commit_at(self) -> Optional[datetime]:
        dated = [c.authored_at for c in self.commits if c.authored_at is not None]
        return min(dated) if dated else None

    @property
    def first_review_at(self) -> Optional[datetime]:
        dated = [r.submitted_at for r in self.reviews if r.submitted_at is not None]
        return min(dated) if dated else None
