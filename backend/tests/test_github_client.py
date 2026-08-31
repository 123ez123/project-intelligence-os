from datetime import datetime, timezone
import base64

import httpx
import pytest

from app.discovery.github import GitHubClient, GitHubRateLimitError, repository_to_candidate


def repository_payload(**overrides):
    payload = {
        "id": 123,
        "name": "ai-animation",
        "full_name": "example/ai-animation",
        "html_url": "https://github.com/example/ai-animation",
        "description": "AI animation workflow",
        "owner": {"login": "example"},
        "fork": False,
        "archived": False,
        "disabled": False,
        "stargazers_count": 42,
        "forks_count": 5,
        "open_issues_count": 3,
        "watchers_count": 42,
        "language": "Python",
        "license": {"spdx_id": "MIT"},
        "topics": ["ai", "animation"],
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-08-30T00:00:00Z",
        "pushed_at": "2026-08-30T00:00:00Z",
    }
    payload.update(overrides)
    return payload


@pytest.mark.asyncio
async def test_search_uses_required_headers_and_maps_repository():
    seen_request: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_request
        seen_request = request
        return httpx.Response(
            200,
            json={"total_count": 1, "incomplete_results": False, "items": [repository_payload()]},
            headers={"x-ratelimit-remaining": "59", "x-ratelimit-reset": "1788134400"},
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="https://api.github.test") as http_client:
        client = GitHubClient(
            token="test-token",
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        result = await client.search_repositories("ai animation", per_page=10)

    assert seen_request is not None
    assert seen_request.headers["x-github-api-version"] == "2026-03-10"
    assert seen_request.headers["authorization"] == "Bearer test-token"
    assert seen_request.url.params["sort"] == "stars"
    assert result.rate_limit_remaining == 59
    candidate = repository_to_candidate(result.repositories[0])
    assert candidate.source_external_id == "123"
    assert candidate.license_spdx == "MIT"
    assert candidate.topics == ("ai", "animation")


@pytest.mark.asyncio
async def test_latest_release_404_means_no_release():
    transport = httpx.MockTransport(lambda _: httpx.Response(404, json={"message": "Not Found"}))
    async with httpx.AsyncClient(transport=transport, base_url="https://api.github.test") as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        assert await client.get_latest_release("example/repo") is None


@pytest.mark.asyncio
async def test_server_error_retries_only_to_configured_limit():
    request_count = 0
    sleeps: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        if request_count == 1:
            return httpx.Response(500, json={"message": "temporary"})
        return httpx.Response(200, json={"total_count": 0, "incomplete_results": False, "items": []})

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="https://api.github.test") as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=1,
            client=http_client,
            sleep=fake_sleep,
        )
        await client.search_repositories("animation")

    assert request_count == 2
    assert sleeps == [0.25]


@pytest.mark.asyncio
async def test_rate_limit_is_not_retried_aggressively():
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(
            403,
            json={"message": "rate limit exceeded"},
            headers={"x-ratelimit-remaining": "0", "retry-after": "120"},
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, base_url="https://api.github.test") as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=3,
            client=http_client,
        )
        with pytest.raises(GitHubRateLimitError) as caught:
            await client.search_repositories("animation")

    assert request_count == 1
    assert caught.value.retry_after_seconds == 120


@pytest.mark.asyncio
async def test_get_readme_decodes_base64_and_keeps_official_url():
    encoded = base64.b64encode("安装：uv run app".encode()).decode()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/example/repo/readme"
        return httpx.Response(
            200,
            json={
                "encoding": "base64",
                "content": encoded,
                "html_url": "https://github.com/example/repo#readme",
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.github.test"
    ) as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        result = await client.get_readme("example/repo")

    assert result == {
        "url": "https://github.com/example/repo#readme",
        "content": "安装：uv run app",
    }


@pytest.mark.asyncio
async def test_get_repository_reads_exact_public_repo():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/example/ai-animation"
        return httpx.Response(200, json=repository_payload())

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.github.test"
    ) as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        repository = await client.get_repository("example/ai-animation")

    assert repository.id == 123
    assert repository.full_name == "example/ai-animation"


@pytest.mark.asyncio
async def test_static_verification_endpoints_pin_commit_and_decode_file():
    encoded = base64.b64encode(b"FROM python:3.12-slim\n").decode()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/example/repo/commits/main":
            return httpx.Response(
                200,
                json={"sha": "commit123", "html_url": "https://github.com/example/repo/commit/commit123"},
            )
        if request.url.path == "/repos/example/repo/git/trees/commit123":
            assert request.url.params["recursive"] == "1"
            return httpx.Response(
                200,
                json={
                    "sha": "tree123",
                    "truncated": False,
                    "tree": [
                        {"path": "Dockerfile", "mode": "100644", "type": "blob", "sha": "blob123", "size": 22}
                    ],
                },
            )
        if request.url.path == "/repos/example/repo/contents/Dockerfile":
            assert request.url.params["ref"] == "commit123"
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "encoding": "base64",
                    "content": encoded,
                    "sha": "blob123",
                    "size": 22,
                    "html_url": "https://github.com/example/repo/blob/commit123/Dockerfile",
                },
            )
        raise AssertionError(f"unexpected request: {request.url}")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.github.test"
    ) as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        commit = await client.get_commit("example/repo", "main")
        tree = await client.get_tree("example/repo", commit.sha)
        content = await client.get_file_text("example/repo", "Dockerfile", ref=commit.sha)

    assert commit.sha == "commit123"
    assert tree.sha == "tree123"
    assert tree.tree[0].path == "Dockerfile"
    assert content is not None
    assert content["content"] == "FROM python:3.12-slim\n"


@pytest.mark.asyncio
async def test_get_blob_enforces_exact_sha_and_size_limit():
    encoded = base64.b64encode(b"safe source").decode()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/example/repo/git/blobs/blob123"
        return httpx.Response(
            200,
            json={
                "sha": "blob123",
                "size": 11,
                "encoding": "base64",
                "content": encoded,
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.github.test"
    ) as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        assert await client.get_blob("example/repo", "blob123", max_bytes=20) == b"safe source"
@pytest.mark.asyncio
async def test_list_open_issues_excludes_pull_requests_and_truncates_body():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/example/repo/issues"
        assert request.url.params["state"] == "open"
        return httpx.Response(
            200,
            json=[
                {
                    "number": 1,
                    "title": "Real issue",
                    "html_url": "https://github.com/example/repo/issues/1",
                    "body": "x" * 5000,
                    "comments": 2,
                },
                {
                    "number": 2,
                    "title": "Pull request",
                    "html_url": "https://github.com/example/repo/pull/2",
                    "body": "not external issue evidence",
                    "comments": 0,
                    "pull_request": {"url": "https://api.github.test/pulls/2"},
                },
            ],
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://api.github.test"
    ) as http_client:
        client = GitHubClient(
            token=None,
            api_base_url="https://api.github.test",
            api_version="2026-03-10",
            timeout_seconds=5,
            max_retries=0,
            client=http_client,
        )
        result = await client.list_open_issues("example/repo", max_items=5)

    assert len(result) == 1
    assert result[0]["number"] == 1
    assert len(result[0]["body"]) == 3000
