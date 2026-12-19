from __future__ import annotations

import base64
from pathlib import Path

import pytest
from pydantic import ValidationError

from filevault.config import parse_master_keys
from tests.conftest import make_settings

KEY = base64.b64encode(b"\x02" * 32).decode()


def test_parse_master_keys() -> None:
    keys = parse_master_keys(f"a:{KEY}, b:{KEY}")
    assert set(keys) == {"a", "b"}


@pytest.mark.parametrize(
    "raw", ["nokey", "a:!!!", "a:" + base64.b64encode(b"short").decode(), f"a:{KEY},a:{KEY}"]
)
def test_parse_master_keys_rejects_bad_input(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_master_keys(raw)


def test_short_secret_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        make_settings(tmp_path, secret_key="short")


def test_active_key_required_with_multiple(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        make_settings(tmp_path, master_keys=f"a:{KEY},b:{KEY}")
    assert (
        make_settings(
            tmp_path, master_keys=f"a:{KEY},b:{KEY}", active_master_key_id="b"
        ).active_master_key_id
        == "b"
    )


def test_s3_requires_bucket(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        make_settings(tmp_path, storage_backend="s3")


def test_csv_lists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FILEVAULT_CORS_ORIGINS", "https://a.example, https://b.example")
    assert make_settings(tmp_path).cors_origins == ["https://a.example", "https://b.example"]
