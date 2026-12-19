"""index for file listing and refresh-token expiry

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_files_owner_deleted_name", "files", ["owner_id", "deleted_at", "name"])
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_refresh_tokens_expires_at", table_name="refresh_tokens")
    op.drop_index("ix_files_owner_deleted_name", table_name="files")
