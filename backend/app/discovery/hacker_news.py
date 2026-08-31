import asyncio
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.enums import SourceType
from app.discovery.candidates import Candidate


class HackerNewsAPIError(RuntimeError):
    pass


class HackerNewsItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int
    type: str
    by: str | None = None
    time: int | None = None
    title: str | None = None
    url: str | None = None
    text: str | None = None
    score: int = 0
    descendants: int = 0
    deleted: bool = False
    dead: bool = False


class HackerNewsClient:
    """Hacker News 官方 Firebase v0 API 的只读适配器。"""

    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: int,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.max_retries = max_retries
        self._sleep = sleep
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": "project-intelligence-os/0.1"},
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "HackerNewsClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def _get_json(self, path: str) -> Any:
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._client.get(path)
            except httpx.TransportError as exc:
                if attempt >= self.max_retries:
                    raise HackerNewsAPIError(f"Hacker News transport error: {exc}") from exc
                await self._sleep(0.25 * (2**attempt))
                continue
            if response.status_code >= 500 and attempt < self.max_retries:
                await self._sleep(0.25 * (2**attempt))
                continue
            if response.is_error:
                raise HackerNewsAPIError(
                    f"Hacker News API request failed: {response.status_code}"
                )
            try:
                return response.json()
            except ValueError as exc:
                raise HackerNewsAPIError("Hacker News response is not valid JSON") from exc
        raise HackerNewsAPIError("Hacker News request failed without a response")

    async def list_candidates(
        self,
        *,
        feed: str = "newstories",
        max_results: int = 30,
        discovered_at: datetime | None = None,
    ) -> list[Candidate]:
        if feed not in {"newstories", "topstories", "beststories", "showstories"}:
            raise ValueError("Unsupported Hacker News feed")
        ids = await self._get_json(f"{feed}.json")
        if not isinstance(ids, list):
            raise HackerNewsAPIError("Hacker News story list schema is invalid")

        current = discovered_at or datetime.now(timezone.utc)
        candidates: list[Candidate] = []
        # 串行且有限地读取 item，避免一次调度制造突发请求。
        for item_id in ids[: max(1, min(max_results, 100))]:
            payload = await self._get_json(f"item/{item_id}.json")
            try:
                item = HackerNewsItem.model_validate(payload)
            except ValidationError as exc:
                raise HackerNewsAPIError("Hacker News item schema is invalid") from exc
            if item.type != "story" or item.deleted or item.dead or not item.title:
                continue
            discussion_url = f"https://news.ycombinator.com/item?id={item.id}"
            canonical_url = item.url if item.url and item.url.startswith(("http://", "https://")) else discussion_url
            candidates.append(
                Candidate(
                    source=SourceType.HACKER_NEWS,
                    source_external_id=str(item.id),
                    canonical_url=canonical_url,
                    source_url=discussion_url,
                    title=item.title,
                    description=item.text,
                    author=item.by,
                    published_at=(
                        datetime.fromtimestamp(item.time, tz=timezone.utc)
                        if item.time is not None
                        else None
                    ),
                    discovered_at=current,
                    raw_metadata=item.model_dump(mode="json"),
                    engagement_score=item.score,
                    comment_count=item.descendants,
                )
            )
        return candidates
