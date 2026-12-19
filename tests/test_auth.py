from __future__ import annotations

from fastapi.testclient import TestClient

from filevault.config import Settings
from tests.conftest import PASSWORD, make_settings, register

API = "/api/v1"


def test_first_user_is_admin_second_is_not(
    client: TestClient, admin: dict[str, str], alice: dict[str, str]
) -> None:
    assert client.get(f"{API}/auth/me", headers=admin).json()["is_admin"] is True
    assert client.get(f"{API}/auth/me", headers=alice).json()["is_admin"] is False


def test_duplicate_email_rejected_case_insensitively(
    client: TestClient, admin: dict[str, str]
) -> None:
    r = client.post(
        f"{API}/auth/register", json={"email": "ADMIN@example.com", "password": PASSWORD}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "conflict"


def test_weak_password_rejected(client: TestClient) -> None:
    for pw in ("short1A", "alllowercase12345", "ALLUPPERCASE12345", "OnlyLettersHere"):
        r = client.post(f"{API}/auth/register", json={"email": "x@example.com", "password": pw})
        assert r.status_code == 422, pw


def test_login_failures_are_generic(client: TestClient, admin: dict[str, str]) -> None:
    bad_pw = client.post(
        f"{API}/auth/login", json={"email": "admin@example.com", "password": "Wrong-Pass-123"}
    )
    no_user = client.post(
        f"{API}/auth/login", json={"email": "ghost@example.com", "password": "Wrong-Pass-123"}
    )
    assert bad_pw.status_code == no_user.status_code == 401
    assert bad_pw.json()["error"]["message"] == no_user.json()["error"]["message"]


def test_requires_token(client: TestClient) -> None:
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client: TestClient, admin: dict[str, str]) -> None:
    login = client.post(
        f"{API}/auth/login", json={"email": "admin@example.com", "password": PASSWORD}
    ).json()
    first = login["refresh_token"]
    second = client.post(f"{API}/auth/refresh", json={"refresh_token": first})
    assert second.status_code == 200
    # Replaying the rotated token is rejected and burns the whole family.
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": first}).status_code == 401
    assert (
        client.post(
            f"{API}/auth/refresh", json={"refresh_token": second.json()["refresh_token"]}
        ).status_code
        == 401
    )


def test_access_token_cannot_be_used_as_refresh(client: TestClient, admin: dict[str, str]) -> None:
    access = admin["Authorization"].split()[1]
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": access}).status_code == 401


def test_logout_revokes_refresh(client: TestClient, admin: dict[str, str]) -> None:
    login = client.post(
        f"{API}/auth/login", json={"email": "admin@example.com", "password": PASSWORD}
    ).json()
    assert (
        client.post(
            f"{API}/auth/logout", json={"refresh_token": login["refresh_token"]}
        ).status_code
        == 204
    )
    assert (
        client.post(
            f"{API}/auth/refresh", json={"refresh_token": login["refresh_token"]}
        ).status_code
        == 401
    )


def test_change_password(client: TestClient, admin: dict[str, str]) -> None:
    old_refresh = client.post(
        f"{API}/auth/login", json={"email": "admin@example.com", "password": PASSWORD}
    ).json()["refresh_token"]
    new = "Brand-New-Pass-42"
    r = client.post(
        f"{API}/auth/change-password",
        headers=admin,
        json={"current_password": "nope", "new_password": new},
    )
    assert r.status_code == 401
    r = client.post(
        f"{API}/auth/change-password",
        headers=admin,
        json={"current_password": PASSWORD, "new_password": new},
    )
    assert r.status_code == 204
    assert (
        client.post(f"{API}/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401
    )
    assert (
        client.post(
            f"{API}/auth/login", json={"email": "admin@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"{API}/auth/login", json={"email": "admin@example.com", "password": new}
        ).status_code
        == 200
    )


def test_disabled_user_loses_access(
    client: TestClient, admin: dict[str, str], alice: dict[str, str]
) -> None:
    alice_id = client.get(f"{API}/auth/me", headers=alice).json()["id"]
    assert (
        client.patch(
            f"{API}/admin/users/{alice_id}", headers=admin, json={"is_active": False}
        ).status_code
        == 200
    )
    assert client.get(f"{API}/auth/me", headers=alice).status_code == 401
    assert (
        client.post(
            f"{API}/auth/login", json={"email": "alice@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )


def test_registration_can_be_disabled(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from filevault.app import create_app

    settings: Settings = make_settings(tmp_path, allow_registration=False)
    app = create_app(settings)
    app.state.container.db.create_all()
    with TestClient(app) as c:
        # The very first account may still bootstrap the instance.
        register(c, "first@example.com")
        r = c.post(
            f"{API}/auth/register", json={"email": "second@example.com", "password": PASSWORD}
        )
        assert r.status_code == 403


def test_auth_rate_limit(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from filevault.app import create_app

    app = create_app(make_settings(tmp_path, auth_rate_limit_per_minute=3))
    app.state.container.db.create_all()
    with TestClient(app) as c:
        codes = [
            c.post(
                f"{API}/auth/login", json={"email": "a@example.com", "password": "x"}
            ).status_code
            for _ in range(5)
        ]
    assert codes[:3] == [401, 401, 401]
    assert codes[3:] == [429, 429]


def test_expired_access_token(client: TestClient, admin: dict[str, str]) -> None:
    """Deterministic: mint a correctly signed token whose expiry is already in the past."""
    from datetime import UTC, datetime, timedelta

    import jwt

    container = client.app.state.container  # type: ignore[attr-defined]
    user_id = client.get(f"{API}/auth/me", headers=admin).json()["id"]
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "iss": "filevault",
            "sub": user_id,
            "typ": "access",
            "jti": "x",
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(hours=1),
        },
        container.settings.secret_key.get_secret_value(),
        algorithm=container.settings.jwt_algorithm,
    )
    assert (
        client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )
