import asyncio
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.enums import SourceType
from app.discovery.candidates import Candidate


class GitHubAPIError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GitHubRateLimitError(GitHubAPIError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 429,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code)
        self.retry_after_seconds = retry_after_seconds


class GitHubOwner(BaseModel):
    login: str


class GitHubLicense(BaseModel):
    spdx_id: str | None = None


class GitHubRepository(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int
    name: str
    full_name: str
    html_url: str
    description: str | None = None
    owner: GitHubOwner
    fork: bool = False
    archived: bool = False
    disabled: bool = False
    stargazers_count: int = 0
    forks_count: int = 0
    open_issues_count: int = 0
    watchers_count: int = 0
    language: str | None = None
    license: GitHubLicense | None = None
    topics: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    pushed_at: datetime | None = None
    default_branch: str = "main"


class GitHubSearchPayload(BaseModel):
    total_count: int
    incomplete_results: bool = False
    items: list[GitHubRepository]


class GitHubRelease(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int
    tag_name: str
    name: str | None = None
    html_url: str
    draft: bool = False
    prerelease: bool = False
    published_at: datetime | None = None


class GitHubReadme(BaseModel):
    encoding: str
    content: str
    html_url: str


class GitHubIssue(BaseModel):
    model_config = ConfigDict(extra="allow")

    number: int
    title: str
    html_url: str
    body: str | None = None
    comments: int = 0
    pull_request: dict[str, Any] | None = None


class GitHubCommit(BaseModel):
    sha: str
    html_url: str


class GitHubTreeEntry(BaseModel):
    path: str
    mode: str
    type: str
    sha: str | None = None
    size: int | None = None


class GitHubTreePayload(BaseModel):
    sha: str
    truncated: bool = False
    tree: list[GitHubTreeEntry]


class GitHubContentFile(BaseModel):
    type: str
    encoding: str | None = None
    content: str | None = None
    sha: str
    size: int
    html_url: str | None = None


class GitHubBlob(BaseModel):
    sha: str
    size: int
    encoding: str
    content: str


@dataclass(frozen=True)
class GitHubSearchResult:
    repositories: list[GitHubRepository]
    total_count: int
    incomplete_results: bool
    rate_limit_remaining: int | None
    rate_limit_reset_at: datetime | None


def _optional_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


class GitHubClient:
    """GitHub REST API 适配器。

    不在这里无限重试。对 403/429 返回可追踪限流错误，
    让 Job 系统稍后重排，避免持续请求导致 GitHub 禁用集成。
    """

    def __init__(
        self,
        *,
        token: str | None,
        api_base_url: str,
        api_version: str,
        timeout_seconds: int,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.max_retries = max_retries
        self._sleep = sleep
        self._owns_client = client is None

        self._headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": api_version,
            "User-Agent": "project-intelligence-os/0.1",
        }
        if token:
            self._headers["Authorization"] = f"Bearer {token}"

        self._client = client or httpx.AsyncClient(
            base_url=api_base_url.rstrip("/"),
            headers=self._headers,
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=True,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "GitHubClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def _request(
        self,
        path: str,
        *,
        params: dict[str, str | int] | None = None,
        allow_not_found: bool = False,
    ) -> httpx.Response | None:
        for attempt in range(self.max_retries + 1):
            try:
                # 即使测试或上层注入了 AsyncClient，也不能丢掉 GitHub 要求的请求头。
                response = await self._client.get(path, params=params, headers=self._headers)
            except httpx.TransportError as exc:
                if attempt >= self.max_retries:
                    raise GitHubAPIError(f"GitHub transport error: {exc}") from exc
                await self._sleep(0.25 * (2**attempt))
                continue

            if response.status_code == 404 and allow_not_found:
                return None

            if response.status_code in {403, 429}:
                remaining = _optional_int(response.headers.get("x-ratelimit-remaining"))
                retry_after = _optional_int(response.headers.get("retry-after"))
                reset_epoch = _optional_int(response.headers.get("x-ratelimit-reset"))
                if retry_after is None and remaining == 0 and reset_epoch is not None:
                    retry_after = max(0, reset_epoch - int(datetime.now(timezone.utc).timestamp()))
                raise GitHubRateLimitError(
                    "GitHub rate limit reached",
                    status_code=response.status_code,
                    retry_after_seconds=retry_after,
                )

            if 500 <= response.status_code < 600:
                if attempt >= self.max_retries:
                    raise GitHubAPIError(
                        f"GitHub server error after retries: {response.status_code}",
                        status_code=response.status_code,
                    )
                await self._sleep(0.25 * (2**attempt))
                continue

            if response.is_error:
                message = "GitHub API request failed"
                try:
                    message = str(response.json().get("message") or message)
                except (ValueError, AttributeError):
                    pass
                raise GitHubAPIError(message, status_code=response.status_code)

            return response

        raise GitHubAPIError("GitHub request failed without a response")

    async def _request_json(
        self,
        path: str,
        *,
        params: dict[str, str | int] | None = None,
        allow_not_found: bool = False,
    ) -> tuple[Any | None, httpx.Headers]:
        response = await self._request(
            path,
            params=params,
            allow_not_found=allow_not_found,
        )
        if response is None:
            return None, httpx.Headers()
        try:
            return response.json(), response.headers
        except ValueError as exc:
            raise GitHubAPIError("GitHub response is not valid JSON") from exc

    @staticmethod
    def _repository_path(full_name: str) -> str:
        owner, separator, repository = full_name.partition("/")
        if not separator or not owner or not repository:
            raise GitHubAPIError(f"Invalid GitHub repository name: {full_name}")
        return f"/repos/{quote(owner, safe='')}/{quote(repository, safe='')}"

    async def search_repositories(
        self,
        query: str,
        *,
        per_page: int = 30,
        page: int = 1,
    ) -> GitHubSearchResult:
        payload, headers = await self._request_json(
            "/search/repositories",
            params={
                "q": query,
                "sort": "stars",
                "order": "desc",
                "per_page": min(max(per_page, 1), 100),
                "page": max(page, 1),
            },
        )
        try:
            parsed = GitHubSearchPayload.model_validate(payload)
        except ValidationError as exc:
            raise GitHubAPIError("GitHub search response schema is invalid") from exc
        reset_epoch = _optional_int(headers.get("x-ratelimit-reset"))
        reset_at = datetime.fromtimestamp(reset_epoch, tz=timezone.utc) if reset_epoch else None
        return GitHubSearchResult(
            repositories=parsed.items,
            total_count=parsed.total_count,
            incomplete_results=parsed.incomplete_results,
            rate_limit_remaining=_optional_int(headers.get("x-ratelimit-remaining")),
            rate_limit_reset_at=reset_at,
        )

    async def get_latest_release(self, full_name: str) -> dict[str, Any] | None:
        path = f"{self._repository_path(full_name)}/releases/latest"
        payload, _ = await self._request_json(path, allow_not_found=True)
        if payload is None:
            return None
        try:
            release = GitHubRelease.model_validate(payload)
        except ValidationError as exc:
            raise GitHubAPIError("GitHub release response schema is invalid") from exc
        return release.model_dump(mode="json")

    async def get_repository(self, full_name: str) -> GitHubRepository:
        payload, _ = await self._request_json(self._repository_path(full_name))
        try:
            return GitHubRepository.model_validate(payload)
        except ValidationError as exc:
            raise GitHubAPIError("GitHub repository response schema is invalid") from exc

    async def get_commit(self, full_name: str, ref: str) -> GitHubCommit:
        payload, _ = await self._request_json(
            f"{self._repository_path(full_name)}/commits/{quote(ref, safe='')}"
        )
        try:
            return GitHubCommit.model_validate(payload)
        except ValidationError as exc:
            raise GitHubAPIError("GitHub commit response schema is invalid") from exc

    async def get_tree(self, full_name: str, ref: str) -> GitHubTreePayload:
        payload, _ = await self._request_json(
            f"{self._repository_path(full_name)}/git/trees/{quote(ref, safe='')}",
            params={"recursive": "1"},
        )
        try:
            return GitHubTreePayload.model_validate(payload)
        except ValidationError as exc:
            raise GitHubAPIError("GitHub tree response schema is invalid") from exc

    async def get_file_text(
        self,
        full_name: str,
        path: str,
        *,
        ref: str,
        max_bytes: int = 256_000,
        max_characters: int = 40_000,
    ) -> dict[str, Any] | None:
        payload, _ = await self._request_json(
            f"{self._repository_path(full_name)}/contents/{quote(path, safe='/')}",
            params={"ref": ref},
            allow_not_found=True,
        )
        if payload is None:
            return None
        try:
            content_file = GitHubContentFile.model_validate(payload)
            if content_file.type != "file" or content_file.encoding != "base64":
                raise ValueError("unsupported repository content")
            if content_file.size > max_bytes or content_file.content is None:
                return {
                    "path": path,
                    "sha": content_file.sha,
                    "size": content_file.size,
                    "url": content_file.html_url,
                    "content": None,
                    "truncated": True,
                }
            decoded = base64.b64decode(content_file.content, validate=False).decode(
                "utf-8", errors="replace"
            )
        except (ValidationError, ValueError) as exc:
            raise GitHubAPIError("GitHub content response schema is invalid") from exc
        return {
            "path": path,
            "sha": content_file.sha,
            "size": content_file.size,
            "url": content_file.html_url,
            "content": decoded[:max_characters],
            "truncated": len(decoded) > max_characters,
        }

    async def get_blob(self, full_name: str, sha: str, *, max_bytes: int) -> bytes:
        """按 L1 已固定的 blob SHA 读取原始字节。

        L2 不解压仓库压缩包，而是逐个取回已列入 tree 的普通文件，
        便于对文件数、总大小和路径穿越做硬限制。
        """
        payload, _ = await self._request_json(
            f"{self._repository_path(full_name)}/git/blobs/{quote(sha, safe='')}"
        )
        try:
            blob = GitHubBlob.model_validate(payload)
            if blob.encoding != "base64" or blob.size > max_bytes:
                raise ValueError("unsupported or oversized blob")
            decoded = base64.b64decode(blob.content, validate=False)
            if len(decoded) > max_bytes:
                raise ValueError("decoded blob exceeds limit")
        except (ValidationError, ValueError) as exc:
            raise GitHubAPIError("GitHub blob response schema is invalid") from exc
        return decoded

    async def get_readme(self, full_name: str, *, max_characters: int = 24000) -> dict[str, str] | None:
        payload, _ = await self._request_json(
            f"{self._repository_path(full_name)}/readme",
            allow_not_found=True,
        )
        if payload is None:
            return None
        try:
            readme = GitHubReadme.model_validate(payload)
            if readme.encoding != "base64":
                raise ValueError("unsupported README encoding")
            decoded = base64.b64decode(readme.content, validate=False).decode("utf-8", errors="replace")
        except (ValidationError, ValueError) as exc:
            raise GitHubAPIError("GitHub README response schema is invalid") from exc
        return {"url": readme.html_url, "content": decoded[:max_characters]}

    async def list_open_issues(
        self,
        full_name: str,
        *,
        max_items: int = 5,
    ) -> list[dict[str, Any]]:
        payload, _ = await self._request_json(
            f"{self._repository_path(full_name)}/issues",
            params={
                "state": "open",
                "sort": "comments",
                "direction": "desc",
                "per_page": min(max(max_items * 2, 1), 30),
            },
        )
        if not isinstance(payload, list):
            raise GitHubAPIError("GitHub issues response schema is invalid")

        issues: list[dict[str, Any]] = []
        try:
            for item in payload:
                issue = GitHubIssue.model_validate(item)
                # GitHub issues endpoint 也会返回 Pull Request，研究投诉时必须排除。
                if issue.pull_request is not None:
                    continue
                issues.append(
                    {
                        "number": issue.number,
                        "title": issue.title,
                        "url": issue.html_url,
                        "body": (issue.body or "")[:3000],
                        "comments": issue.comments,
                    }
                )
                if len(issues) >= max_items:
                    break
        except ValidationError as exc:
            raise GitHubAPIError("GitHub issues response schema is invalid") from exc
        return issues


def repository_to_candidate(
    repository: GitHubRepository,
    *,
    discovered_at: datetime | None = None,
) -> Candidate:
    current = discovered_at or datetime.now(timezone.utc)
    return Candidate(
        source=SourceType.GITHUB,
        source_external_id=str(repository.id),
        canonical_url=repository.html_url,
        title=repository.full_name,
        description=repository.description,
        author=repository.owner.login,
        published_at=repository.created_at,
        discovered_at=current,
        raw_metadata=repository.model_dump(mode="json"),
        is_fork=repository.fork,
        archived=repository.archived,
        disabled=repository.disabled,
        stars=repository.stargazers_count,
        forks=repository.forks_count,
        open_issues=repository.open_issues_count,
        watchers=repository.watchers_count,
        primary_language=repository.language,
        license_spdx=repository.license.spdx_id if repository.license else None,
        topics=tuple(repository.topics),
        repository_created_at=repository.created_at,
        repository_updated_at=repository.updated_at,
        last_commit_at=repository.pushed_at,
    )
