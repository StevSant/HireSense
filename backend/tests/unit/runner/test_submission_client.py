from pathlib import Path

import httpx
import pytest

from hiresense.runner.client import SubmissionClient


@pytest.fixture()
async def client():
    client = SubmissionClient("https://api.test", "token")
    await client._http.aclose()
    client._http = httpx.AsyncClient(
        base_url="https://api.test",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=request.url.path.encode())
        ),
    )
    yield client
    await client.aclose()


@pytest.mark.parametrize(("kind", "name"), [("cv", "cv.pdf"), ("cover_letter", "cover-letter.pdf")])
async def test_the_employer_sees_a_plain_file_name(client, kind, name):
    """The form shows the attached file's name, so no tool name or internal id."""
    path = Path(await client.artifact("app-1", kind))
    assert path.name == name


async def test_two_applications_never_share_a_file(client):
    first = Path(await client.artifact("app-1", "cv"))
    second = Path(await client.artifact("app-2", "cv"))
    assert first != second
    assert first.read_bytes() == b"/applications/app-1/cv.pdf"
