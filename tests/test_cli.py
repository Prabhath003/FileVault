from __future__ import annotations

import base64
from pathlib import Path

import pytest
from typer.testing import CliRunner

from filevault.cli import app
from filevault.config import get_settings

runner = CliRunner()


@pytest.fixture(autouse=True)
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FILEVAULT_SECRET_KEY", "z" * 48)
    monkeypatch.setenv("FILEVAULT_MASTER_KEYS", "k1:" + base64.b64encode(b"\x07" * 32).decode())
    monkeypatch.setenv("FILEVAULT_DATABASE_URL", f"sqlite:///{tmp_path / 'cli.db'}")
    monkeypatch.setenv("FILEVAULT_STORAGE_LOCAL_PATH", str(tmp_path / "blobs"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_generate_commands() -> None:
    key = runner.invoke(app, ["generate-key", "prod1"]).output.strip()
    kid, _, b64 = key.partition(":")
    assert kid == "prod1" and len(base64.b64decode(b64)) == 32
    assert len(runner.invoke(app, ["generate-secret"]).output.strip()) >= 48
    assert runner.invoke(app, ["version"]).exit_code == 0


def test_migrate_then_admin_then_maintenance() -> None:
    assert runner.invoke(app, ["migrate"]).exit_code == 0
    r = runner.invoke(app, ["create-admin", "root@example.com", "--password", "Sup3r-Secret-Pass"])
    assert r.exit_code == 0 and "created administrator" in r.output
    again = runner.invoke(
        app, ["create-admin", "root@example.com", "--password", "Sup3r-Secret-Pass"]
    )
    assert "promoted" in again.output
    assert "re-wrapped 0" in runner.invoke(app, ["rotate-keys"]).output
    assert runner.invoke(app, ["verify"]).exit_code == 0
    assert "purged 0" in runner.invoke(app, ["purge-trash"]).output


def test_export_openapi(tmp_path: Path) -> None:
    out = tmp_path / "o.json"
    assert runner.invoke(app, ["export-openapi", "--output", str(out)]).exit_code == 0
    assert '"/api/v1/files"' in out.read_text()


def test_migrate_creates_missing_sqlite_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nested = tmp_path / "does" / "not" / "exist" / "fv.db"
    monkeypatch.setenv("FILEVAULT_DATABASE_URL", f"sqlite:///{nested}")
    get_settings.cache_clear()
    assert runner.invoke(app, ["migrate"]).exit_code == 0
    assert nested.exists()


def test_prune_removes_expired_tokens_and_old_audit_only(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from filevault.config import get_settings
    from filevault.container import Container
    from filevault.models import AuditEvent, RefreshToken, User

    assert runner.invoke(app, ["migrate"]).exit_code == 0
    now = datetime.now(UTC)
    c = Container.build(get_settings())
    with c.db.session() as s:
        s.add(User(id="u1", email="a@b.c", password_hash="x", quota_bytes=1))
        s.flush()
        for jti, delta in (("old", -1), ("live", 1)):
            s.add(
                RefreshToken(
                    id=jti, user_id="u1", family_id="f", expires_at=now + timedelta(days=delta)
                )
            )
        s.add(AuditEvent(action="old", created_at=now - timedelta(days=400)))
        s.add(AuditEvent(action="new", created_at=now - timedelta(days=1)))
    c.db.dispose()
    out = runner.invoke(app, ["prune"]).output
    assert "refresh_tokens: 1" in out and "audit_events: 1" in out
    c = Container.build(get_settings())
    with c.db.session() as s:
        assert [t.id for t in s.query(RefreshToken)] == ["live"]
        assert [e.action for e in s.query(AuditEvent)] == ["new"]
    c.db.dispose()
