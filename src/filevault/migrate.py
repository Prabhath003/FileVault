"""Programmatic Alembic access (works from source tree and installed wheel)."""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config

from filevault.config import get_settings


def alembic_config(url: str | None = None) -> Config:
    here = Path(__file__).resolve().parent
    # Source checkout: <root>/alembic.ini + <root>/migrations; wheel: bundled in the package.
    for ini, scripts in (
        (here.parent.parent / "alembic.ini", here.parent.parent / "migrations"),
        (here / "alembic.ini", here / "migrations"),
    ):
        if ini.exists():
            config = Config(str(ini))
            config.set_main_option("script_location", str(scripts))
            config.set_main_option(
                "sqlalchemy.url", (url or get_settings().database_url).replace("%", "%%")
            )
            return config
    raise RuntimeError("alembic configuration not found")
