from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import upload

API = "/api/v1"


def test_admin_endpoints_forbidden_for_regular_users(
    client: TestClient, alice: dict[str, str]
) -> None:
    for path in ("/admin/users", "/admin/audit", "/admin/stats"):
        assert client.get(f"{API}{path}", headers=alice).status_code == 403


def test_admin_user_management(
    client: TestClient, admin: dict[str, str], alice: dict[str, str]
) -> None:
    users = client.get(f"{API}/admin/users", headers=admin).json()
    assert users["total"] == 2
    alice_id = next(u["id"] for u in users["items"] if u["email"] == "alice@example.com")
    r = client.patch(f"{API}/admin/users/{alice_id}", headers=admin, json={"quota_bytes": 123})
    assert r.json()["quota_bytes"] == 123
    assert client.patch(f"{API}/admin/users/nope", headers=admin, json={}).status_code == 404


def test_admin_cannot_demote_self(client: TestClient, admin: dict[str, str]) -> None:
    me = client.get(f"{API}/auth/me", headers=admin).json()["id"]
    assert (
        client.patch(f"{API}/admin/users/{me}", headers=admin, json={"is_admin": False}).status_code
        == 422
    )
    assert (
        client.patch(
            f"{API}/admin/users/{me}", headers=admin, json={"is_active": False}
        ).status_code
        == 422
    )


def test_audit_trail(client: TestClient, admin: dict[str, str], alice: dict[str, str]) -> None:
    upload(client, alice)
    client.post(
        f"{API}/auth/login", json={"email": "alice@example.com", "password": "bad-Password-1"}
    )
    actions = {
        e["action"]
        for e in client.get(f"{API}/admin/audit?limit=500", headers=admin).json()["items"]
    }
    assert {"user.register", "auth.login", "auth.login_failed", "file.upload"} <= actions
    only = client.get(f"{API}/admin/audit?action=file.upload", headers=admin).json()
    assert only["total"] == 1


def test_stats(client: TestClient, admin: dict[str, str], alice: dict[str, str]) -> None:
    upload(client, alice, b"12345")
    s = client.get(f"{API}/admin/stats", headers=admin).json()
    assert (s["users"], s["files"], s["versions"], s["stored_bytes"]) == (2, 1, 1, 5)


def test_health_ready_metrics(client: TestClient) -> None:
    assert client.get("/healthz").json()["status"] == "ok"
    ready = client.get("/readyz")
    assert ready.status_code == 200 and ready.json()["checks"] == {
        "database": "ok",
        "storage": "ok",
    }
    client.get("/healthz")
    metrics = client.get("/metrics").text
    assert 'filevault_http_requests_total{method="GET",route="/healthz",status="200"}' in metrics


def test_readiness_degrades_when_storage_down(client: TestClient, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def boom() -> None:
        raise OSError("disk gone")

    monkeypatch.setattr(client.app.state.container.storage, "check", boom)  # type: ignore[attr-defined]
    r = client.get("/readyz")
    assert r.status_code == 503 and r.json()["checks"]["storage"] == "unavailable"


def test_security_headers_and_request_id(client: TestClient) -> None:
    r = client.get("/healthz", headers={"X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert (
        client.get("/healthz", headers={"X-Request-ID": "bad id!\n"}).headers["x-request-id"]
        != "bad id!\n"
    )


def test_error_shape(client: TestClient) -> None:
    body = client.get(f"{API}/files").json()["error"]
    assert (body["code"] == "unauthenticated" and body["request_id"] is None) or body["request_id"]
    v = client.post(f"{API}/auth/login", json={"email": "not-an-email"}).json()["error"]
    assert v["code"] == "validation_error" and v["details"]["errors"]


def _login_ips(app) -> list[str | None]:  # type: ignore[no-untyped-def]
    from sqlalchemy import select

    from filevault.models import AuditEvent

    with app.state.container.db.session() as s:
        rows = s.scalars(
            select(AuditEvent).where(AuditEvent.action == "auth.login").order_by(AuditEvent.id)
        )
        return [e.ip_address for e in rows]


def _login_with_xff(tmp_path, **settings) -> list[str | None]:  # type: ignore[no-untyped-def]
    from filevault.app import create_app
    from tests.conftest import PASSWORD, make_settings

    app = create_app(make_settings(tmp_path, **settings))
    app.state.container.db.create_all()
    with TestClient(app) as c:
        c.post(f"{API}/auth/register", json={"email": "ip@example.com", "password": PASSWORD})
        c.post(
            f"{API}/auth/login",
            json={"email": "ip@example.com", "password": PASSWORD},
            headers={"X-Forwarded-For": "198.51.100.7, 203.0.113.9, 10.0.0.1"},
        )
    return _login_ips(app)


def test_forwarded_for_ignored_from_untrusted_peer(tmp_path) -> None:  # type: ignore[no-untyped-def]
    assert _login_with_xff(tmp_path) == ["testclient"]  # a spoofed header must not be believed


def test_forwarded_for_uses_rightmost_untrusted_hop(tmp_path) -> None:  # type: ignore[no-untyped-def]
    ips = _login_with_xff(tmp_path, trusted_proxies=["testclient", "10.0.0.1"])
    assert ips == ["203.0.113.9"]  # 198.51.100.7 is client-supplied and therefore not trusted


def test_docs_can_be_disabled(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from filevault.app import create_app
    from tests.conftest import make_settings

    app = create_app(make_settings(tmp_path, docs_enabled=False))
    with TestClient(app) as c:
        assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404
