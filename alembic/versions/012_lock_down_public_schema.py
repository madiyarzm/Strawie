"""Lock Supabase's public API out of every table.

Enables row level security (with no policies) on every table in `public` and
revokes all privileges from the `anon` and `authenticated` roles, including
default privileges for future tables. The backend connects as the table owner,
which bypasses RLS, so the app is unaffected. See app/db/lockdown.py.

Revision ID: 012
Revises: 011
Create Date: 2026-12-08
"""

from alembic import op

from app.db.lockdown import lock_down_public_schema


revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    lock_down_public_schema(op.get_bind())


def downgrade() -> None:
    # Deliberately a no-op: re-opening the tables to the public API is never wanted.
    pass
