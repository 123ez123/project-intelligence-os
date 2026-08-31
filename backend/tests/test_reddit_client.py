from datetime import datetime, timezone

import httpx
import pytest

from app.core.enums import SourceType
from app.discovery.reddit import RedditClient


@pytest.mark.asyncio
async def test_reddit_uses_oauth_identity_and_maps_listing():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/api/v1/access_token":
            return httpx.Response(200, json={"access_token": "test-token"})
        return httpx.Response(
            200,
            json={
                "data": {
                    "after": None,
                    "children": [
                        {
                            "data": {
                                "id": "abc",
                                "name": "t3_abc",
                                "title": "AI workflow for animation",
                                "author": "builder",
                                "created_utc": 1788134400,
                                "url": "https://github.com/Example/AnimateAgent",
                                "permalink": "/r/opensource/comments/abc/project/",
                                "selftext": "An open source agent workflow",
                                "subreddit": "opensource",
                                "score": 18,
                                "num_comments": 4,
                            }
                        }
                    ],
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = RedditClient(
            client_id="client",
            client_secret="secret",
            user_agent="project-intelligence-os/0.1 by test-owner",
            oauth_base_url="https://oauth.reddit.com",
            token_url="https://www.reddit.com/api/v1/access_token",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        candidates = await client.list_candidates(
            subreddits=("opensource", "LocalLLaMA"),
            max_results=10,
            discovered_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
        )

    assert requests[0].headers.get("authorization", "").startswith("Basic ")
    assert requests[1].headers["authorization"] == "Bearer test-token"
    assert requests[1].headers["user-agent"] == "project-intelligence-os/0.1 by test-owner"
    assert requests[1].url.path == "/r/opensource+LocalLLaMA/new"
    assert requests[1].url.params["raw_json"] == "1"
    assert candidates[0].source == SourceType.REDDIT
    assert candidates[0].source_external_id == "t3_abc"
    assert candidates[0].comment_count == 4
