import httpx
import pytest

from farmOS import AsyncFarmClient

HOST = "http://farm.test"
FILE_DOC = {
    "data": {"type": "file--file", "id": "f1", "attributes": {"filename": "cert.pdf"}}
}


def _upload_server(seen):
    def handler(request):
        if request.url.path == "/session/token":
            return httpx.Response(200, text="TOKEN1")
        seen.append(request)
        return httpx.Response(201, json=FILE_DOC)

    return httpx.MockTransport(handler)


@pytest.mark.anyio
async def test_upload_posts_binary_to_field_route():
    seen = []
    async with AsyncFarmClient(HOST, transport=_upload_server(seen)) as farm:
        doc = await farm.resource.upload(
            "asset",
            "animal",
            "a-1",
            "image",
            filename="cert.pdf",
            content=b"%PDF-1.4 fake",
        )
    request = seen[0]
    assert request.method == "POST"
    assert request.url.path == "/api/asset/animal/a-1/image"
    assert request.headers["Content-Type"] == "application/octet-stream"
    assert request.headers["Content-Disposition"] == 'file; filename="cert.pdf"'
    assert request.headers["Accept"] == "application/vnd.api+json"
    assert request.headers["X-CSRF-Token"] == "TOKEN1"
    assert request.content == b"%PDF-1.4 fake"
    assert doc["data"]["id"] == "f1"


@pytest.mark.anyio
async def test_upload_raises_on_http_error():
    def handler(request):
        if request.url.path == "/session/token":
            return httpx.Response(200, text="TOKEN1")
        return httpx.Response(422, json={"errors": []})

    async with AsyncFarmClient(HOST, transport=httpx.MockTransport(handler)) as farm:
        with pytest.raises(httpx.HTTPStatusError):
            await farm.resource.upload(
                "asset", "animal", "a-1", "image", filename="x", content=b"x"
            )


@pytest.mark.anyio
async def test_helper_upload_delegates():
    seen = []
    async with AsyncFarmClient(HOST, transport=_upload_server(seen)) as farm:
        doc = await farm.asset.upload("animal", "a-1", "image", "cert.pdf", b"bytes")
    assert seen[0].url.path == "/api/asset/animal/a-1/image"
    assert doc["data"]["type"] == "file--file"


@pytest.mark.anyio
async def test_upload_rejects_hostile_filename():
    def handler(request):
        raise AssertionError("no request should be sent")

    async with AsyncFarmClient(HOST, transport=httpx.MockTransport(handler)) as farm:
        with pytest.raises(ValueError):
            await farm.resource.upload(
                "asset",
                "animal",
                "a-1",
                "image",
                filename='a".txt\r\nX-Evil: 1',
                content=b"x",
            )


@pytest.mark.anyio
async def test_upload_rejects_hostile_field():
    def handler(request):
        raise AssertionError("no request should be sent")

    async with AsyncFarmClient(HOST, transport=httpx.MockTransport(handler)) as farm:
        with pytest.raises(ValueError):
            await farm.resource.upload(
                "asset",
                "animal",
                "a-1",
                "../log/observation",
                filename="ok.txt",
                content=b"x",
            )
