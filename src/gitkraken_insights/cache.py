"""Minimal on-disk cache for GitHub API responses.

The tool is read-only and can end up making hundreds of requests per repo
(one per PR for commits/reviews/files). Caching raw JSON by URL means a
second run against the same repo/PR is free and avoids burning through
GitHub's rate limit during iteration.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Optional

DEFAULT_CACHE_DIR = Path(os.environ.get("GITKRAKEN_INSIGHTS_CACHE_DIR", ".cache/gitkraken_insights"))
DEFAULT_TTL_SECONDS = 6 * 60 * 60  # 6 hours: PR/review data changes slowly


class DiskCache:
    def __init__(self, directory: Path = DEFAULT_CACHE_DIR, ttl_seconds: int = DEFAULT_TTL_SECONDS):
        self.directory = directory
        self.ttl_seconds = ttl_seconds

    def _path_for(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.directory / f"{digest}.json"

    def get(self, key: str) -> Optional[Any]:
        path = self._path_for(key)
        if not path.exists():
            return None
        if time.time() - path.stat().st_mtime > self.ttl_seconds:
            return None
        try:
            with path.open("r", encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError):
            return None

    def set(self, key: str, value: Any) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path_for(key)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(value, fh)


class NullCache:
    """Disables caching entirely, for callers that want strictly fresh data."""

    def get(self, key: str) -> Optional[Any]:
        return None

    def set(self, key: str, value: Any) -> None:
        return None
