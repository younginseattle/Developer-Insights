"""Thin, read-only GitHub REST API v3 client.

Handles auth, pagination (via Link headers), rate-limit backoff, and
response caching. Nothing here mutates state on GitHub — this tool only
ever issues GET requests.
"""

from __future__ import annotations

import os
import time
from typing import Any, Optional

import requests

from .cache import DiskCache, NullCache

API_BASE = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


class RateLimitExceeded(GitHubError):
    def __init__(self, reset_at: Optional[int]):
        self.reset_at = reset_at
        msg = "GitHub API rate limit exceeded"
        if reset_at:
            msg += f"; resets at unix time {reset_at}"
        super().__init__(msg)


class GitHubClient:
    def __init__(
        self,
        token: Optional[str] = None,
        cache: Optional[object] = None,
        session: Optional[requests.Session] = None,
        max_retries: int = 3,
    ):
        self.token = token or os.environ.get("GITHUB_TOKEN")
        self.cache = cache if cache is not None else DiskCache()
        self.session = session or requests.Session()
        self.max_retries = max_retries

    def _headers(self) -> dict:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "gitkraken-insights-prototype",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _get(self, url: str, params: Optional[dict] = None) -> requests.Response:
        cache_key = f"{url}?{sorted((params or {}).items())}"
        attempt = 0
        while True:
            attempt += 1
            resp = self.session.get(url, headers=self._headers(), params=params, timeout=30)
            if resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0":
                reset = resp.headers.get("X-RateLimit-Reset")
                raise RateLimitExceeded(int(reset) if reset else None)
            if resp.status_code >= 500 and attempt <= self.max_retries:
                time.sleep(2 ** attempt)
                continue
            if resp.status_code == 404:
                raise GitHubError(f"Not found: {url}")
            if not resp.ok:
                raise GitHubError(f"GitHub API error {resp.status_code} for {url}: {resp.text[:300]}")
            return resp

    def get_json(self, path: str, params: Optional[dict] = None) -> Any:
        """GET a single (non-paginated) resource, using the cache."""
        url = path if path.startswith("http") else f"{API_BASE}{path}"
        cache_key = f"{url}::{sorted((params or {}).items())}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        data = self._get(url, params).json()
        self.cache.set(cache_key, data)
        return data

    def get_paginated(self, path: str, params: Optional[dict] = None, per_page: int = 100) -> list:
        """GET all pages of a list endpoint, using the cache per-page."""
        url = path if path.startswith("http") else f"{API_BASE}{path}"
        params = dict(params or {})
        params.setdefault("per_page", per_page)

        results: list = []
        page = params.get("page", 1)
        current_url = url
        current_params: Optional[dict] = params

        while current_url:
            cache_key = f"{current_url}::{sorted((current_params or {}).items())}::page={page}"
            cached = self.cache.get(cache_key)
            if cached is not None:
                results.extend(cached)
                next_url = None
            else:
                resp = self._get(current_url, current_params)
                data = resp.json()
                self.cache.set(cache_key, data)
                results.extend(data)
                next_url = resp.links.get("next", {}).get("url")

            if next_url:
                current_url = next_url
                current_params = None
                page += 1
            else:
                current_url = None

        return results
