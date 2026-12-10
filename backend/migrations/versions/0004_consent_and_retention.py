"""consent and retention fields on users

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10

For A5: consent time and privacy-notice version (DPDP Act 2023), and the
activity dates used to delete accounts unused for 12 months.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('consent_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('policy_version', sa.String(length=16), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('last_active_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('inactivity_warned_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('inactivity_warned_at')
        batch_op.drop_column('last_active_at')
        batch_op.drop_column('policy_version')
        batch_op.drop_column('consent_at')
