from __future__ import annotations

import os

import pytest

from filevault.security.crypto import (
    HEADER_SIZE,
    CryptoError,
    Keyring,
    WrappedKey,
    ciphertext_size,
    decrypt_stream,
    encrypt_stream,
)

KEY = os.urandom(32)


def roundtrip(data: bytes, chunk: int = 64, block: int = 10) -> bytes:
    blocks = [data[i : i + block] for i in range(0, len(data), block)]
    enc = b"".join(encrypt_stream(KEY, blocks, chunk))
    return b"".join(decrypt_stream(KEY, [enc[i : i + 7] for i in range(0, len(enc), 7)]))


@pytest.mark.parametrize("size", [0, 1, 63, 64, 65, 127, 128, 129, 1000])
def test_roundtrip_boundaries(size: int) -> None:
    data = os.urandom(size)
    assert roundtrip(data) == data


@pytest.mark.parametrize("size", [0, 1, 64, 65, 128, 1000])
def test_ciphertext_size_matches(size: int) -> None:
    enc = b"".join(encrypt_stream(KEY, [os.urandom(size)], 64))
    assert len(enc) == ciphertext_size(size, 64)


def test_ciphertext_is_randomised() -> None:
    a = b"".join(encrypt_stream(KEY, [b"same"], 64))
    b = b"".join(encrypt_stream(KEY, [b"same"], 64))
    assert a != b


def test_tampering_is_detected() -> None:
    enc = bytearray(b"".join(encrypt_stream(KEY, [os.urandom(300)], 64)))
    enc[HEADER_SIZE + 5] ^= 1
    with pytest.raises(CryptoError):
        list(decrypt_stream(KEY, [bytes(enc)]))


def test_truncation_at_chunk_boundary_is_detected() -> None:
    enc = b"".join(encrypt_stream(KEY, [os.urandom(300)], 64))
    chunk = 64 + 16
    with pytest.raises(CryptoError):
        list(decrypt_stream(KEY, [enc[: HEADER_SIZE + 2 * chunk]]))


def test_chunk_reordering_is_detected() -> None:
    enc = b"".join(encrypt_stream(KEY, [os.urandom(300)], 64))
    chunk = 80
    body = enc[HEADER_SIZE:]
    swapped = body[chunk : 2 * chunk] + body[:chunk] + body[2 * chunk :]
    with pytest.raises(CryptoError):
        list(decrypt_stream(KEY, [enc[:HEADER_SIZE] + swapped]))


def test_empty_and_garbage_input() -> None:
    with pytest.raises(CryptoError):
        list(decrypt_stream(KEY, []))
    with pytest.raises(CryptoError):
        list(decrypt_stream(KEY, [b"x" * 100]))


def test_wrong_key_fails() -> None:
    enc = b"".join(encrypt_stream(KEY, [b"secret"], 64))
    with pytest.raises(CryptoError):
        list(decrypt_stream(os.urandom(32), [enc]))


def test_keyring_wrap_unwrap_and_rotation() -> None:
    old, new = os.urandom(32), os.urandom(32)
    ring_old = Keyring({"old": old}, "old")
    data_key = Keyring.generate_data_key()
    wrapped = ring_old.wrap(data_key)
    ring_new = Keyring({"old": old, "new": new}, "new")
    assert ring_new.unwrap(wrapped) == data_key
    rewrapped = ring_new.rewrap(wrapped)
    assert rewrapped.master_key_id == "new"
    assert Keyring({"new": new}, "new").unwrap(rewrapped) == data_key


def test_keyring_rejects_unknown_key_and_swapped_id() -> None:
    ring = Keyring({"a": os.urandom(32), "b": os.urandom(32)}, "a")
    wrapped = ring.wrap(b"x" * 32)
    with pytest.raises(CryptoError):
        ring.unwrap(WrappedKey("zzz", wrapped.ciphertext))
    with pytest.raises(CryptoError):  # key id is bound as AAD
        ring.unwrap(WrappedKey("b", wrapped.ciphertext))
    with pytest.raises(ValueError):
        Keyring({"a": b"short"}, "a")
