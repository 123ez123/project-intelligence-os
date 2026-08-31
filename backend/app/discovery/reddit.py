import asyncio
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.enums import SourceType
from app.discovery.candidates import Candidate


class RedditAPIError(RuntimeError):
    pass


class RedditPost(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    name: str
    title: str
    author: str | None = None
    created_utc: float
    url: str
    permalink: str
    selftext: str = ""
    subreddit: str
    score: int = 0
    num_comments: int = 0
    over_18: bool = False
    stickied: bool = False


class RedditChild(BaseModel):
    data: RedditPost


class RedditListingData(BaseModel):
    children: list[RedditChild] = Field(default_factory=list)
    after: str | None = None


class RedditListing(BaseModel):
    data: RedditListingData


class RedditClient:
    """Reddit OAuth Data API 只读适配器，不使用匿名 JSON 抓取。"""

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        user_agent: str,
        oauth_base_url: str,
        token_url: str,
        timeout_seconds: int,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not client_id or not client_secret:
            raise RedditAPIError("Reddit OAuth client ID and secret are required")
        if not user_agent.strip():
            raise RedditAPIError("Reddit requires a descriptive User-Agent")
        self.client_id = client_id
        self.client_secret = client_secret
        self.user_agent = user_agent
        self.oauth_base_url = oauth_base_url.rstrip("/")
        self.token_url = token_url
        self.max_retries = max_retries
        self._sleep = sleep
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds))
        self._access_token: str | None = None

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "RedditClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def _authenticate(self) -> str:
        response = await self._client.post(
            self.token_url,
            data={"grant_type": "client_credentials"},
            auth=(self.client_id, self.client_secret),
            headers={"User-Agent": self.user_agent},
        )
        if response.is_error:
            raise RedditAPIError(f"Reddit OAuth failed: {response.status_code}")
        try:
            token = response.json().get("access_token")
        except (ValueError, AttributeError) as exc:
            raise RedditAPIError("Reddit OAuth response is invalid") from exc
        if not token:
            raise RedditAPIError("Reddit OAuth response has no access token")
        self._access_token = str(token)
        return self._access_token

    async def _get_listing(self, path: str, *, limit: int) -> Any:
        token = self._access_token or await self._authenticate()
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._client.get(
                    f"{self.oauth_base_url}{path}",
                    params={"limit": limit, "raw_json": 1},
                    headers={
                        "Authorization": f"Bearer {token}",
                        "User-Agent": self.user_agent,
                    },
                )
            except httpx.TransportError as exc:
                if attempt >= self.max_retries:
                    raise RedditAPIError(f"Reddit transport error: {exc}") from exc
                await self._sleep(0.25 * (2**attempt))
                continue
            if response.status_code == 401 and attempt == 0:
                token = await self._authenticate()
                continue
            if response.status_code in {429} or response.status_code >= 500:
                if attempt < self.max_retries:
                    await self._sleep(0.25 * (2**attempt))
                    continue
            if response.is_error:
                raise RedditAPIError(f"Reddit API request failed: {response.status_code}")
            try:
                return response.json()
            except ValueError as exc:
                raise RedditAPIError("Reddit response is not valid JSON") from exc
        raise RedditAPIError("Reddit request failed without a response")

    async def list_candidates(
        self,
        *,
        subreddits: tuple[str, ...],
        max_results: int = 30,
        discovered_at: datetime | None = None,
    ) -> list[Candidate]:
        clean = tuple(value.strip() for value in subreddits if value.strip())
        if not clean:
            raise ValueError("At least one subreddit is required")
        joined = "+".join(quote(value, safe="") for value in clean)
        limit = max(1, min(max_results, 100))
        payload = await self._get_listing(f"/r/{joined}/new", limit=limit)
        try:
            listing = RedditListing.model_validate(payload)
        except ValidationError as exc:
            raise RedditAPIError("Reddit listing schema is invalid") from exc

        current = discovered_at or datetime.now(timezone.utc)
        candidates: list[Candidate] = []
        for child in listing.data.children:
            post = child.data
            if post.over_18 or post.stickied:
                continue
            source_url = f"https://www.reddit.com{post.permalink}"
            canonical_url = post.url if post.url.startswith(("http://", "https://")) else source_url
            candidates.append(
                Candidate(
                    source=SourceType.REDDIT,
                    source_external_id=post.name,
                    canonical_url=canonical_url,
                    source_url=source_url,
                    title=post.title,
                    description=post.selftext or None,
                    author=post.author,
                    published_at=datetime.fromtimestamp(post.created_utc, tz=timezone.utc),
                    discovered_at=current,
                    raw_metadata=post.model_dump(mode="json"),
                    engagement_score=post.score,
                    comment_count=post.num_comments,
                )
            )
        return candidates
