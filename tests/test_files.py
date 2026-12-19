from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from filevault.config import Settings
from tests.conftest import make_settings, register, upload

API = "/api/v1"


def test_upload_download_roundtrip_and_encrypted_at_rest(
    client: TestClient, alice: dict[str, str], settings: Settings
) -> None:
    content = b"top secret payload " * 500
    meta = upload(client, alice, content, "secret.txt")
    assert meta["size"] == len(content)
    assert meta["sha256"] == hashlib.sha256(content).hexdigest()
    assert meta["version"] == 1

    r = client.get(f"{API}/files/{meta['id']}/content", headers=alice)
    assert r.status_code == 200
    assert r.content == content
    assert "secret.txt" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"

    blobs = [p for p in Path(settings.storage_local_path).rglob("*") if p.is_file()]
    assert len(blobs) == 1
    assert b"top secret" not in blobs[0].read_bytes()


def test_empty_file(client: TestClient, alice: dict[str, str]) -> None:
    meta = upload(client, alice, b"", "empty.bin")
    assert client.get(f"{API}/files/{meta['id']}/content", headers=alice).content == b""


def test_files_are_private_to_owner(
    client: TestClient, alice: dict[str, str], bob: dict[str, str]
) -> None:
    meta = upload(client, alice)
    fid = meta["id"]
    assert client.get(f"{API}/files/{fid}", headers=bob).status_code == 404
    assert client.get(f"{API}/files/{fid}/content", headers=bob).status_code == 404
    assert client.delete(f"{API}/files/{fid}", headers=bob).status_code == 404
    assert client.get(f"{API}/files", headers=bob).json()["total"] == 0


def test_requires_auth(client: TestClient) -> None:
    assert client.get(f"{API}/files").status_code == 401
    assert client.post(f"{API}/files", files={"file": ("a", b"x")}).status_code == 401


def test_versions(client: TestClient, alice: dict[str, str]) -> None:
    meta = upload(client, alice, b"v1")
    r = client.put(
        f"{API}/files/{meta['id']}/content",
        headers=alice,
        files={"file": ("a.txt", b"version two", "text/plain")},
    )
    assert r.status_code == 200 and r.json()["version"] == 2
    assert client.get(f"{API}/files/{meta['id']}/content", headers=alice).content == b"version two"
    assert client.get(f"{API}/files/{meta['id']}/content?version=1", headers=alice).content == b"v1"
    assert (
        client.get(f"{API}/files/{meta['id']}/content?version=9", headers=alice).status_code == 404
    )
    versions = client.get(f"{API}/files/{meta['id']}/versions", headers=alice).json()
    assert [v["number"] for v in versions] == [2, 1]


def test_version_pruning(tmp_path: Path) -> None:
    from filevault.app import create_app

    app = create_app(make_settings(tmp_path, max_versions_per_file=2))
    app.state.container.db.create_all()
    with TestClient(app) as c:
        h = register(c, "p@example.com")
        meta = upload(c, h, b"1")
        for n in (b"22", b"333", b"4444"):
            c.put(f"{API}/files/{meta['id']}/content", headers=h, files={"file": ("a.txt", n)})
        assert [
            v["number"] for v in c.get(f"{API}/files/{meta['id']}/versions", headers=h).json()
        ] == [4, 3]
        assert len([p for p in (tmp_path / "blobs").rglob("*") if p.is_file()]) == 2
        assert c.get(f"{API}/auth/me", headers=h).json()["used_bytes"] == 3 + 4


def test_quota_enforced_and_released(tmp_path: Path) -> None:
    from filevault.app import create_app

    app = create_app(make_settings(tmp_path, default_quota_bytes=100))
    app.state.container.db.create_all()
    with TestClient(app) as c:
        h = register(c, "q@example.com")
        meta = upload(c, h, b"x" * 60)
        r = c.post(f"{API}/files", headers=h, files={"file": ("b", b"y" * 60)})
        assert r.status_code == 507 and r.json()["error"]["code"] == "quota_exceeded"
        assert c.get(f"{API}/auth/me", headers=h).json()["used_bytes"] == 60
        assert (
            len([p for p in (tmp_path / "blobs").rglob("*") if p.is_file()]) == 1
        )  # rejected upload left nothing
        assert c.delete(f"{API}/files/{meta['id']}", headers=h).status_code == 204
        assert c.get(f"{API}/auth/me", headers=h).json()["used_bytes"] == 0
        assert not [p for p in (tmp_path / "blobs").rglob("*") if p.is_file()]


def test_max_upload_size(tmp_path: Path) -> None:
    from filevault.app import create_app

    app = create_app(make_settings(tmp_path, max_upload_bytes=100))
    app.state.container.db.create_all()
    with TestClient(app) as c:
        h = register(c, "m@example.com")
        r = c.post(f"{API}/files", headers=h, files={"file": ("big", os.urandom(500))})
        assert r.status_code == 413
        assert c.get(f"{API}/auth/me", headers=h).json()["used_bytes"] == 0


def test_trash_restore_purge(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice)["id"]
    assert client.post(f"{API}/files/{fid}/trash", headers=alice).status_code == 204
    assert client.get(f"{API}/files", headers=alice).json()["total"] == 0
    assert client.get(f"{API}/files?trashed=true", headers=alice).json()["total"] == 1
    assert client.get(f"{API}/files/{fid}/content", headers=alice).status_code == 404
    assert client.post(f"{API}/files/{fid}/restore", headers=alice).json()["deleted_at"] is None
    assert client.get(f"{API}/files", headers=alice).json()["total"] == 1
    assert client.delete(f"{API}/files/{fid}", headers=alice).status_code == 204
    assert client.get(f"{API}/files/{fid}", headers=alice).status_code == 404


def test_purge_expired_trash(tmp_path: Path) -> None:
    from filevault.app import create_app
    from filevault.services.files import FileService

    app = create_app(make_settings(tmp_path, trash_retention_days=0))
    app.state.container.db.create_all()
    with TestClient(app) as c:
        h = register(c, "t@example.com")
        fid = upload(c, h)["id"]
        c.post(f"{API}/files/{fid}/trash", headers=h)
        container = app.state.container
        with container.db.session() as s:
            assert FileService(container).purge_expired_trash(s) == 1
        assert c.get(f"{API}/files/{fid}", headers=h).status_code == 404
        assert c.get(f"{API}/auth/me", headers=h).json()["used_bytes"] == 0


def test_listing_search_folders_and_pagination(client: TestClient, alice: dict[str, str]) -> None:
    upload(client, alice, b"1", "report.pdf", "/work/2026")
    upload(client, alice, b"2", "notes.txt", "/work")
    upload(client, alice, b"3", "100%_done.txt", "/")
    assert client.get(f"{API}/files?folder=/work", headers=alice).json()["total"] == 1
    assert client.get(f"{API}/files?q=REPORT", headers=alice).json()["total"] == 1
    assert (
        client.get(f"{API}/files?q=%25", headers=alice).json()["total"] == 1
    )  # wildcard is escaped
    page = client.get(f"{API}/files?limit=2&offset=0", headers=alice).json()
    assert len(page["items"]) == 2 and page["total"] == 3
    assert client.get(f"{API}/files/folders?folder=/", headers=alice).json()["subfolders"] == [
        "/work"
    ]
    assert client.get(f"{API}/files/folders?folder=/work", headers=alice).json()["subfolders"] == [
        "/work/2026"
    ]


def test_rename_and_move_with_validation(client: TestClient, alice: dict[str, str]) -> None:
    fid = upload(client, alice)["id"]
    r = client.patch(
        f"{API}/files/{fid}", headers=alice, json={"name": "b.txt", "folder": "x/../y//z"}
    )
    assert r.status_code == 200 and (r.json()["name"], r.json()["folder"]) == ("b.txt", "/y/z")
    for bad in ("../evil", "a/b", ".."):
        assert (
            client.patch(f"{API}/files/{fid}", headers=alice, json={"name": bad}).status_code == 422
        ), bad


def test_folder_path_cannot_escape_root(client: TestClient, alice: dict[str, str]) -> None:
    meta = upload(client, alice, b"x", "a.txt", "../../etc")
    assert meta["folder"] == "/etc"


def test_tampered_blob_is_detected_not_served(settings: Settings) -> None:
    from filevault.app import create_app

    app = create_app(settings)
    app.state.container.db.create_all()
    plaintext = b"A" * 5000
    with TestClient(app, raise_server_exceptions=False) as c:
        h = register(c, "tamper@example.com")
        fid = upload(c, h, plaintext)["id"]
        blob = next(p for p in Path(settings.storage_local_path).rglob("*") if p.is_file())
        data = bytearray(blob.read_bytes())
        data[100] ^= 0xFF  # inside the first encrypted chunk
        blob.write_bytes(bytes(data))
        try:
            body = c.get(f"{API}/files/{fid}/content", headers=h).content
        except Exception:  # aborted connection is an acceptable outcome
            body = b""
        assert plaintext not in body and b"A" * 16 not in body  # nothing unauthenticated leaks
        assert _verify(c)  # and the integrity check reports it


def test_missing_blob_gives_500_integrity_error(
    client: TestClient, alice: dict[str, str], settings: Settings
) -> None:
    fid = upload(client, alice)["id"]
    next(p for p in Path(settings.storage_local_path).rglob("*") if p.is_file()).unlink()
    r = client.get(f"{API}/files/{fid}/content", headers=alice)
    assert r.status_code == 500 and r.json()["error"]["code"] == "integrity_failure"


def _verify(client: TestClient) -> list[str]:
    from filevault.services.files import FileService

    container = client.app.state.container  # type: ignore[attr-defined]
    with container.db.session() as s:
        return FileService(container).verify_integrity(s)


def test_verify_clean_and_key_rotation(tmp_path: Path) -> None:
    import base64

    from filevault.app import create_app
    from filevault.services.files import FileService

    k1 = "k1:" + base64.b64encode(b"\x01" * 32).decode()
    k2 = "k2:" + base64.b64encode(b"\x02" * 32).decode()
    app = create_app(make_settings(tmp_path, master_keys=k1))
    app.state.container.db.create_all()
    with TestClient(app) as c:
        h = register(c, "r@example.com")
        fid = upload(c, h, b"rotate me")["id"]
    # Restart with both keys, k2 active, then rotate.
    app2 = create_app(make_settings(tmp_path, master_keys=f"{k1},{k2}", active_master_key_id="k2"))
    with TestClient(app2) as c:
        container = app2.state.container
        with container.db.session() as s:
            assert FileService(container).rotate_keys(s) == 1
        with container.db.session() as s:
            assert FileService(container).rotate_keys(s) == 0
    # k1 can now be retired entirely.
    app3 = create_app(make_settings(tmp_path, master_keys=k2))
    with TestClient(app3) as c:
        h = {
            "Authorization": "Bearer "
            + c.post(
                f"{API}/auth/login", json={"email": "r@example.com", "password": "Correct-Horse-9"}
            ).json()["access_token"]
        }
        assert c.get(f"{API}/files/{fid}/content", headers=h).content == b"rotate me"
        container = app3.state.container
        with container.db.session() as s:
            assert FileService(container).verify_integrity(s) == []


def test_failed_metadata_write_leaves_no_blob_and_no_quota(
    client: TestClient, alice: dict[str, str], settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from filevault.services.files import FileService

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("db exploded")

    monkeypatch.setattr(FileService, "_prune_versions", boom)
    plain = TestClient(client.app, raise_server_exceptions=False)
    r = plain.post(f"{API}/files", headers=alice, files={"file": ("a.txt", b"payload")})
    assert r.status_code == 500
    assert not [p for p in Path(settings.storage_local_path).rglob("*") if p.is_file()]
    assert client.get(f"{API}/auth/me", headers=alice).json()["used_bytes"] == 0
    assert client.get(f"{API}/files", headers=alice).json()["total"] == 0


def test_concurrent_version_conflict_is_409(
    client: TestClient, alice: dict[str, str], settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from filevault.services.files import FileService

    fid = upload(client, alice, b"one")["id"]
    original = FileService._record_version

    def racing(self: FileService, session, user, file, **kw):  # type: ignore[no-untyped-def]
        # Simulate another request having already created version 2.
        if file is not None:
            from filevault.models import FileVersion

            session.add(
                FileVersion(
                    file_id=file.id,
                    number=2,
                    size=0,
                    sha256="0" * 64,
                    storage_key="race/x",
                    wrapped_key=b"x",
                    master_key_id="k1",
                )
            )
            session.flush()
        return original(self, session, user, file, **kw)

    monkeypatch.setattr(FileService, "_record_version", racing)
    r = client.put(f"{API}/files/{fid}/content", headers=alice, files={"file": ("a.txt", b"two")})
    assert r.status_code == 409
    assert len([p for p in Path(settings.storage_local_path).rglob("*") if p.is_file()]) == 1
