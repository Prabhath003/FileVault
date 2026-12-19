from __future__ import annotations

from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from filevault.storage import BlobNotFoundError, LocalStorage
from filevault.storage.s3 import S3Storage


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "src.bin"
    path.write_bytes(b"0123456789" * 1000)
    return path


def exercise(storage, source: Path) -> None:  # type: ignore[no-untyped-def]
    assert not storage.exists("ab/key1")
    storage.put_file("ab/key1", source)
    assert storage.exists("ab/key1")
    assert b"".join(storage.open("ab/key1", chunk_size=777)) == source.read_bytes()
    storage.check()
    storage.delete("ab/key1")
    storage.delete("ab/key1")  # idempotent
    assert not storage.exists("ab/key1")
    with pytest.raises(BlobNotFoundError):
        storage.open("ab/key1")


def test_local(tmp_path: Path, source: Path) -> None:
    exercise(LocalStorage(tmp_path / "root"), source)


@pytest.mark.parametrize("key", ["../escape", "/abs", "a/../../b", "a\\b", "", ".hidden/../x"])
def test_local_rejects_path_traversal(tmp_path: Path, key: str) -> None:
    storage = LocalStorage(tmp_path / "root")
    with pytest.raises(ValueError):
        storage.exists(key)


def test_local_atomic_write_leaves_no_temp_files(tmp_path: Path, source: Path) -> None:
    storage = LocalStorage(tmp_path / "root")
    storage.put_file("a/b", source)
    assert [p.name for p in (tmp_path / "root" / "a").iterdir()] == ["b"]


@mock_aws
def test_s3(source: Path) -> None:
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket="vault")
    exercise(S3Storage("vault", prefix="fv/", client=client), source)
    client.put_object(Bucket="vault", Key="fv/x", Body=b"1")
    assert client.list_objects_v2(Bucket="vault")["KeyCount"] == 1


@mock_aws
def test_s3_check_fails_for_missing_bucket() -> None:
    client = boto3.client("s3", region_name="us-east-1")
    with pytest.raises(Exception):  # noqa: B017
        S3Storage("missing", client=client).check()


@mock_aws
def test_app_end_to_end_on_s3(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from filevault.app import create_app
    from tests.conftest import make_settings, register, upload

    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket="vault")
    storage = S3Storage("vault", prefix="fv/", client=client)
    app = create_app(make_settings(tmp_path), storage=storage)
    app.state.container.db.create_all()
    with TestClient(app) as c:
        h = register(c, "s3@example.com")
        meta = upload(c, h, b"stored in s3")
        assert c.get(f"/api/v1/files/{meta['id']}/content", headers=h).content == b"stored in s3"
        raw = client.list_objects_v2(Bucket="vault")["Contents"][0]["Key"]
        assert b"stored in s3" not in client.get_object(Bucket="vault", Key=raw)["Body"].read()
