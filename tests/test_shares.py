from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update

from filevault.models import ShareLink
from tests.conftest import upload

API = "/api/v1"


def make_share(client: TestClient, headers: dict[str, str], fid: str, **body: object) -> dict:  # type: ignore[type-arg]
    r = client.post(f"{API}/files/{fid}/shares", headers=headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_public_download_without_auth(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice, b"shared content", "doc.txt")["id"]
    share = make_share(client, alice, fid)
    assert share["url"].endswith(f"/s/{share['token']}")
    info = client.get(f"{API}/public/{share['token']}").json()
    assert info["name"] == "doc.txt" and info["requires_password"] is False
    assert client.get(f"/s/{share['token']}").content == b"shared content"
    assert client.get(f"{API}/public/{share['token']}/content").content == b"shared content"


def test_token_is_not_stored_in_plaintext(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice)["id"]
    token = make_share(client, alice, fid)["token"]
    listed = client.get(f"{API}/files/{fid}/shares", headers=alice).json()
    assert len(listed) == 1 and "token" not in listed[0]
    with client.app.state.container.db.session() as s:  # type: ignore[attr-defined]
        assert all(token != row.token_hash for row in s.query(ShareLink))


def test_unknown_token_404(client: TestClient) -> None:
    assert client.get(f"{API}/public/nope").status_code == 404


def test_password_protected(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice, b"pw")["id"]
    token = make_share(client, alice, fid, password="open-sesame")["token"]
    assert client.get(f"{API}/public/{token}").json()["requires_password"] is True
    assert client.get(f"/s/{token}").status_code == 401
    assert client.get(f"/s/{token}", headers={"X-Share-Password": "wrong"}).status_code == 401
    assert client.get(f"/s/{token}", headers={"X-Share-Password": "open-sesame"}).content == b"pw"


def test_download_limit(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice)["id"]
    token = make_share(client, alice, fid, max_downloads=2)["token"]
    assert [client.get(f"/s/{token}").status_code for _ in range(3)] == [200, 200, 410]
    assert client.get(f"{API}/files/{fid}/shares", headers=alice).json()[0]["download_count"] == 2


def test_failed_password_does_not_consume_download(
    client: TestClient, alice: dict[str, str]
) -> None:
    fid = upload(client, alice)["id"]
    token = make_share(client, alice, fid, max_downloads=1, password="secret")["token"]
    client.get(f"/s/{token}", headers={"X-Share-Password": "bad"})
    assert client.get(f"/s/{token}", headers={"X-Share-Password": "secret"}).status_code == 200


def test_expiry(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice)["id"]
    share = make_share(client, alice, fid, expires_in_seconds=60)
    with client.app.state.container.db.session() as s:  # type: ignore[attr-defined]
        s.execute(update(ShareLink).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert client.get(f"/s/{share['token']}").status_code == 410


def test_ttl_policy_cap(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice)["id"]
    r = client.post(f"{API}/files/{fid}/shares", headers=alice, json={"expires_in_seconds": 10**9})
    assert r.status_code == 422
    capped = make_share(client, alice, fid, expires_in_seconds=None)
    assert capped["expires_at"] is not None


def test_revoke_only_by_creator(
    client: TestClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    fid = upload(client, alice)["id"]
    share = make_share(client, alice, fid)
    assert client.delete(f"{API}/shares/{share['id']}", headers=bob).status_code == 404
    assert client.delete(f"{API}/shares/{share['id']}", headers=alice).status_code == 204
    assert client.get(f"/s/{share['token']}").status_code == 410


def test_cannot_share_others_files(
    client: TestClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    fid = upload(client, alice)["id"]
    assert client.post(f"{API}/files/{fid}/shares", headers=bob, json={}).status_code == 404


def test_trashed_file_share_stops_working(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice)["id"]
    token = make_share(client, alice, fid)["token"]
    client.post(f"{API}/files/{fid}/trash", headers=alice)
    assert client.get(f"/s/{token}").status_code == 404


def test_shares_serve_latest_version(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice, b"old")["id"]
    token = make_share(client, alice, fid)["token"]
    client.put(f"{API}/files/{fid}/content", headers=alice, files={"file": ("a.txt", b"new")})
    assert client.get(f"/s/{token}").content == b"new"
