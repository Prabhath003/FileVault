"""Envelope encryption and streaming authenticated encryption.

Every stored file version gets its own random 256-bit *data key*. File content is
encrypted with that key using AES-256-GCM in a chunked, STREAM-style construction so
arbitrarily large files can be encrypted and decrypted with constant memory. The data
key itself is encrypted ("wrapped") with a *master key* and stored in the database.
Master keys never touch disk via FileVault; they come from configuration and can be
rotated by re-wrapping data keys (no file content needs to be rewritten).

Ciphertext layout::

    header  = MAGIC(4) | FORMAT_VERSION(1) | chunk_size(4, big-endian) | nonce_prefix(7)
    chunk_i = AES-GCM(key, nonce=nonce_prefix | i(4, BE) | last_flag(1), plaintext_i,
                      aad=header)

All chunks except the last carry exactly ``chunk_size`` plaintext bytes; the final chunk
carries 0..chunk_size bytes and has ``last_flag = 1``. Binding the chunk index and the
last-chunk flag into the nonce prevents reordering, truncation and extension attacks.
"""

from __future__ import annotations

import os
import struct
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"FVLT"
FORMAT_VERSION = 1
HEADER_STRUCT = struct.Struct(">4sBI7s")
HEADER_SIZE = HEADER_STRUCT.size  # 16
TAG_SIZE = 16
NONCE_SIZE = 12
NONCE_PREFIX_SIZE = 7
DATA_KEY_SIZE = 32
MAX_CHUNKS = 2**32
_WRAP_AAD_PREFIX = b"filevault:data-key:v1:"


class CryptoError(Exception):
    """Raised when ciphertext is malformed, tampered with, or keys do not match."""


@dataclass(frozen=True, slots=True)
class WrappedKey:
    master_key_id: str
    ciphertext: bytes


class Keyring:
    """Holds master keys and wraps/unwraps per-file data keys."""

    def __init__(self, keys: dict[str, bytes], active_key_id: str) -> None:
        if active_key_id not in keys:
            raise ValueError("active master key id is not in the keyring")
        for key_id, key in keys.items():
            if len(key) != DATA_KEY_SIZE:
                raise ValueError(f"master key {key_id!r} must be {DATA_KEY_SIZE} bytes")
        self._keys = {key_id: AESGCM(key) for key_id, key in keys.items()}
        self.active_key_id = active_key_id

    @property
    def key_ids(self) -> frozenset[str]:
        return frozenset(self._keys)

    @staticmethod
    def generate_data_key() -> bytes:
        return AESGCM.generate_key(bit_length=256)

    def wrap(self, data_key: bytes) -> WrappedKey:
        nonce = os.urandom(NONCE_SIZE)
        aad = _WRAP_AAD_PREFIX + self.active_key_id.encode()
        ciphertext = self._keys[self.active_key_id].encrypt(nonce, data_key, aad)
        return WrappedKey(self.active_key_id, nonce + ciphertext)

    def unwrap(self, wrapped: WrappedKey) -> bytes:
        cipher = self._keys.get(wrapped.master_key_id)
        if cipher is None:
            raise CryptoError(f"unknown master key id {wrapped.master_key_id!r}")
        nonce, ciphertext = wrapped.ciphertext[:NONCE_SIZE], wrapped.ciphertext[NONCE_SIZE:]
        aad = _WRAP_AAD_PREFIX + wrapped.master_key_id.encode()
        try:
            return cipher.decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            raise CryptoError("data key could not be unwrapped") from exc

    def rewrap(self, wrapped: WrappedKey) -> WrappedKey:
        """Re-encrypt a data key under the active master key."""
        return self.wrap(self.unwrap(wrapped))


def _nonce(prefix: bytes, index: int, last: bool) -> bytes:
    if index >= MAX_CHUNKS:
        raise CryptoError("stream exceeds the maximum number of chunks")
    return prefix + index.to_bytes(4, "big") + (b"\x01" if last else b"\x00")


def encrypt_stream(
    data_key: bytes, plaintext: Iterable[bytes], chunk_size: int = 64 * 1024
) -> Iterator[bytes]:
    """Encrypt an iterable of arbitrarily sized byte blocks, yielding ciphertext blocks."""
    if chunk_size <= 0 or chunk_size > 0xFFFFFFFF:
        raise ValueError("invalid chunk size")
    cipher = AESGCM(data_key)
    prefix = os.urandom(NONCE_PREFIX_SIZE)
    header = HEADER_STRUCT.pack(MAGIC, FORMAT_VERSION, chunk_size, prefix)
    yield header

    buffer = bytearray()
    index = 0
    for block in plaintext:
        buffer += block
        # Emit a full chunk only once we know more data follows it.
        while len(buffer) > chunk_size:
            chunk = bytes(buffer[:chunk_size])
            del buffer[:chunk_size]
            yield cipher.encrypt(_nonce(prefix, index, last=False), chunk, header)
            index += 1
    yield cipher.encrypt(_nonce(prefix, index, last=True), bytes(buffer), header)


def decrypt_stream(data_key: bytes, ciphertext: Iterable[bytes]) -> Iterator[bytes]:
    """Decrypt a stream produced by :func:`encrypt_stream`, yielding plaintext blocks.

    Raises :class:`CryptoError` on any tampering, truncation or key mismatch. Plaintext
    blocks are only yielded after their authentication tag has been verified.
    """
    cipher = AESGCM(data_key)
    buffer = bytearray()
    header: bytes | None = None
    enc_chunk = 0
    prefix = b""
    index = 0

    def open_chunk(chunk: bytes, last: bool) -> bytes:
        if header is None:  # pragma: no cover - guarded by caller
            raise CryptoError("missing header")
        try:
            return cipher.decrypt(_nonce(prefix, index, last), chunk, header)
        except InvalidTag as exc:
            raise CryptoError("ciphertext failed authentication") from exc

    for block in ciphertext:
        buffer += block
        if header is None:
            if len(buffer) < HEADER_SIZE:
                continue
            header = bytes(buffer[:HEADER_SIZE])
            del buffer[:HEADER_SIZE]
            magic, version, chunk_size, prefix = HEADER_STRUCT.unpack(header)
            if magic != MAGIC or version != FORMAT_VERSION or chunk_size == 0:
                raise CryptoError("unrecognised ciphertext header")
            enc_chunk = chunk_size + TAG_SIZE
        while len(buffer) > enc_chunk:
            chunk = bytes(buffer[:enc_chunk])
            del buffer[:enc_chunk]
            yield open_chunk(chunk, last=False)
            index += 1

    if header is None:
        raise CryptoError("ciphertext is truncated (missing header)")
    if len(buffer) < TAG_SIZE:
        raise CryptoError("ciphertext is truncated (missing final chunk)")
    yield open_chunk(bytes(buffer), last=True)


def ciphertext_size(plaintext_size: int, chunk_size: int) -> int:
    """Exact size of the ciphertext produced for ``plaintext_size`` bytes."""
    chunks = max(1, -(-plaintext_size // chunk_size))
    return HEADER_SIZE + plaintext_size + chunks * TAG_SIZE
