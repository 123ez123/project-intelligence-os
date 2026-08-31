from datetime import datetime, timezone

import httpx
import pytest

from app.core.enums import SourceType
from app.discovery.hacker_news import HackerNewsClient
from app.discovery.filters import evaluate_candidate


@pytest.mark.asyncio
async def test_hacker_news_official_feed_maps_story_to_candidate():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path.endswith("/newstories.json"):
            return httpx.Response(200, json=[101, 102])
        if request.url.path.endswith("/item/101.json"):
            return httpx.Response(
                200,
                json={
                    "id": 101,
                    "type": "story",
                    "by": "maker",
                    "time": 1788134400,
                    "title": "Open source AI animation agent",
                    "url": "https://github.com/Example/AnimateAgent?utm_source=hn",
                    "score": 42,
                    "descendants": 9,
                },
            )
        return httpx.Response(200, json={"id": 102, "type": "comment"})

    async with httpx.AsyncClient(
        base_url="https://hacker-news.firebaseio.com/v0/",
        transport=httpx.MockTransport(handler),
    ) as http_client:
        client = HackerNewsClient(
            base_url="https://hacker-news.firebaseio.com/v0",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        candidates = await client.list_candidates(
            max_results=2,
            discovered_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
        )

    assert seen == ["/v0/newstories.json", "/v0/item/101.json", "/v0/item/102.json"]
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.source == SourceType.HACKER_NEWS
    assert candidate.source_external_id == "101"
    assert candidate.source_url == "https://news.ycombinator.com/item?id=101"
    assert candidate.engagement_score == 42
    assert candidate.comment_count == 9
    assert evaluate_candidate(candidate).accepted is True
