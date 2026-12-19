"""Command line interface: serve, migrate and operate a FileVault instance."""

from __future__ import annotations

import base64
import os
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from filevault import __version__
from filevault.container import Container

app = typer.Typer(help="FileVault administration CLI.", no_args_is_help=True, add_completion=False)


@contextmanager
def _container() -> Iterator[Container]:
    """Build the application container and always release its database connections."""
    from filevault.config import get_settings

    container = Container.build(get_settings())
    try:
        yield container
    finally:
        container.db.dispose()


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@app.command("generate-key")
def generate_key(
    key_id: Annotated[str, typer.Argument(help="Identifier for the new key")] = "k1",
) -> None:
    """Generate a master key entry for FILEVAULT_MASTER_KEYS."""
    typer.echo(f"{key_id}:{base64.b64encode(os.urandom(32)).decode()}")


@app.command("generate-secret")
def generate_secret() -> None:
    """Generate a value for FILEVAULT_SECRET_KEY."""
    typer.echo(secrets.token_urlsafe(48))


@app.command()
def serve(
    host: str = "0.0.0.0",  # noqa: S104 - container-friendly default, overridable
    port: int = 8000,
    workers: int = 1,
    reload: bool = False,
) -> None:
    """Run the API server."""
    import uvicorn

    uvicorn.run(
        "filevault.app:create_app",
        factory=True,
        host=host,
        port=port,
        workers=workers,
        reload=reload,
        proxy_headers=False,
        server_header=False,
    )


@app.command()
def migrate(revision: str = "head") -> None:
    """Apply database migrations."""
    from alembic import command

    from filevault.migrate import alembic_config

    command.upgrade(alembic_config(), revision)


@app.command("rotate-keys")
def rotate_keys() -> None:
    """Re-wrap all data keys under the active master key (file contents are untouched)."""
    from filevault.services.files import FileService

    with _container() as c, c.db.session() as session:
        count = FileService(c).rotate_keys(session)
        active = c.keyring.active_key_id
    typer.echo(f"re-wrapped {count} data key(s) under {active!r}")


@app.command()
def verify(
    limit: Annotated[int | None, typer.Option(help="Only check this many versions")] = None,
) -> None:
    """Decrypt stored files and verify their checksums."""
    from filevault.services.files import FileService

    with _container() as c, c.db.session() as session:
        problems = FileService(c).verify_integrity(session, limit=limit)
    for problem in problems:
        typer.echo(f"PROBLEM {problem}", err=True)
    if problems:
        raise typer.Exit(1)
    typer.echo("all checked versions verified")


@app.command("purge-trash")
def purge_trash() -> None:
    """Permanently delete files whose trash retention period has elapsed."""
    from filevault.services.files import FileService

    with _container() as c, c.db.session() as session:
        count = FileService(c).purge_expired_trash(session)
    typer.echo(f"purged {count} file(s)")


@app.command()
def prune() -> None:
    """Delete expired refresh tokens and audit events past their retention period."""
    from filevault.services.maintenance import prune as run_prune

    with _container() as c, c.db.session() as session:
        counts = run_prune(session, c.settings.audit_retention_days)
    typer.echo(", ".join(f"{k}: {v}" for k, v in counts.items()))


@app.command("create-admin")
def create_admin(
    email: str,
    password: Annotated[str, typer.Option(prompt=True, hide_input=True, confirmation_prompt=True)],
) -> None:
    """Create an administrator account (or promote an existing user)."""
    from sqlalchemy import select

    from filevault.models import User
    from filevault.services.auth import AuthService, normalize_email

    with _container() as c, c.db.session() as session:
        existing = session.scalar(select(User).where(User.email == normalize_email(email)))
        if existing:
            existing.is_admin = True
            typer.echo(f"promoted {existing.email}")
            return
        user = AuthService(c).register(session, email, password, None)
        user.is_admin = True
        typer.echo(f"created administrator {user.email}")


@app.command("export-openapi")
def export_openapi(output: Path = Path("openapi.json")) -> None:
    """Write the OpenAPI schema to a file."""
    import json

    from filevault.app import create_app

    output.write_text(json.dumps(create_app().openapi(), indent=2))
    typer.echo(f"wrote {output}")
