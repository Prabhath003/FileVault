from __future__ import annotations

import base64
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from filevault.app import create_app
from filevault.config import Environment, Settings

PASSWORD = "Correct-Horse-9"


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": Environment.TEST,
        "secret_key": "s" * 48,
        "master_keys": "k1:" + base64.b64encode(b"\x01" * 32).decode(),
        "database_url": f"sqlite:///{tmp_path / 'test.db'}",
        "storage_local_path": tmp_path / "blobs",
        "log_json": False,
        "log_level": "WARNING",
        "auth_rate_limit_per_minute": 0,
        "encryption_chunk_bytes": 1024,
        "default_quota_bytes": 10 * 1024 * 1024,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def _dispose_containers(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Close every engine a test creates so SQLite connections never leak between tests."""
    from filevault.container import Container

    created: list[Container] = []
    original = Container.build.__func__  # type: ignore[attr-defined]

    def tracking(cls: type[Container], *args: object, **kwargs: object) -> Container:
        container = original(cls, *args, **kwargs)
        created.append(container)
        return container

    monkeypatch.setattr(Container, "build", classmethod(tracking))
    yield
    for container in created:
        container.db.dispose()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    app.state.container.db.create_all()
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    assert (
        client.post(
            "/api/v1/auth/register", json={"email": email, "password": password}
        ).status_code
        == 201
    )
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin(client: TestClient) -> dict[str, str]:
    """First registered account is the administrator."""
    return register(client, "admin@example.com")


@pytest.fixture
def alice(client: TestClient, admin: dict[str, str]) -> dict[str, str]:
    return register(client, "alice@example.com")


@pytest.fixture
def bob(client: TestClient, admin: dict[str, str]) -> dict[str, str]:
    return register(client, "bob@example.com")


def upload(
    client: TestClient,
    headers: dict[str, str],
    content: bytes = b"hello world",
    name: str = "a.txt",
    folder: str = "/",
) -> dict:  # type: ignore[type-arg]
    response = client.post(
        "/api/v1/files",
        headers=headers,
        files={"file": (name, content, "text/plain")},
        data={"folder": folder},
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


os.environ.setdefault("FILEVAULT_LOG_JSON", "false")
