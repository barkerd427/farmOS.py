import httpx
import pytest

from farmOS import AsyncFarmClient

HOST = "http://farm.test"
CREATED = {"data": {"type": "log--observation", "id": "abc", "attributes": {}}}


def _csrf_server(state):
    """A farmOS-like server: writes need the current CSRF token."""

    def handler(request):
        state["calls"].append((request.method, request.url.path))
        if request.url.path == "/session/token":
            return httpx.Response(200, text=state["token"])
        if request.method in ("POST", "PATCH", "DELETE"):
            if request.headers.get("X-CSRF-Token") != state["token"]:
                return httpx.Response(
                    403, text='{"message":"X-CSRF-Token request header is missing"}'
                )
            return httpx.Response(201, json=CREATED)
        return httpx.Response(200, json={"data": []})

    return httpx.MockTransport(handler)


@pytest.mark.anyio
async def test_write_fetches_token_once_and_sends_header():
    state = {"token": "TOKEN1", "calls": []}
    async with AsyncFarmClient(HOST, transport=_csrf_server(state)) as farm:
        await farm.resource.send("log", "observation", {"attributes": {"name": "a"}})
        await farm.resource.send("log", "observation", {"attributes": {"name": "b"}})
    fetches = [c for c in state["calls"] if c[1] == "/session/token"]
    assert len(fetches) == 1  # cached across writes


@pytest.mark.anyio
async def test_reads_never_fetch_token():
    state = {"token": "TOKEN1", "calls": []}
    async with AsyncFarmClient(HOST, transport=_csrf_server(state)) as farm:
        await farm.resource.get("log", "observation")
    assert ("GET", "/session/token") not in state["calls"]


@pytest.mark.anyio
async def test_rotated_token_refetched_and_retried_once():
    state = {"token": "TOKEN1", "calls": []}
    transport = _csrf_server(state)
    async with AsyncFarmClient(HOST, transport=transport) as farm:
        await farm.resource.send("log", "observation", {"attributes": {"name": "a"}})
        state["token"] = "TOKEN2"  # server rotates the token
        await farm.resource.send("log", "observation", {"attributes": {"name": "b"}})
    fetches = [c for c in state["calls"] if c[1] == "/session/token"]
    assert len(fetches) == 2  # initial + one refetch after the CSRF 403


@pytest.mark.anyio
async def test_genuine_403_passes_through_without_retry():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/session/token":
            return httpx.Response(200, text="TOKEN1")
        return httpx.Response(403, text='{"message":"Insufficient scope."}')

    async with AsyncFarmClient(HOST, transport=httpx.MockTransport(handler)) as farm:
        response = await farm.request("POST", "api/log/observation", json={})
    assert response.status_code == 403
    assert calls.count("/session/token") == 1  # no refetch, no retry
    assert calls.count("/api/log/observation") == 1
