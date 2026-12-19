"""Application container: wires settings, database, storage, keys and tokens together."""

from __future__ import annotations

from dataclasses import dataclass

from filevault.config import Settings
from filevault.db import Database
from filevault.security.crypto import Keyring
from filevault.security.tokens import TokenService
from filevault.storage import StorageBackend, build_storage


@dataclass(slots=True)
class Container:
    settings: Settings
    db: Database
    storage: StorageBackend
    keyring: Keyring
    tokens: TokenService

    @classmethod
    def build(cls, settings: Settings, storage: StorageBackend | None = None) -> Container:
        return cls(
            settings=settings,
            db=Database(
                settings.database_url,
                settings.database_echo,
                settings.database_pool_size,
                settings.database_max_overflow,
            ),
            storage=storage or build_storage(settings),
            keyring=Keyring(settings.parsed_master_keys(), settings.active_master_key_id),
            tokens=TokenService(
                settings.secret_key.get_secret_value(),
                settings.jwt_algorithm,
                settings.access_token_ttl_seconds,
                settings.refresh_token_ttl_seconds,
            ),
        )
