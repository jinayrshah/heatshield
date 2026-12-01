"""telegram bot conversations

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01

For the A2 Telegram bot: the conversations table, and one account per Telegram
chat (a unique index on users.telegram_chat_id where it is not empty).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('conversations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('channel', sa.String(length=16), nullable=False),
    sa.Column('sender_id', sa.String(length=64), nullable=False),
    sa.Column('state', sa.String(length=32), nullable=False),
    sa.Column('data', sa.JSON(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('channel', 'sender_id', name='uq_conversation_sender')
    )
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.create_index('uq_users_telegram_chat', ['telegram_chat_id'], unique=True, sqlite_where=sa.text("telegram_chat_id != ''"), postgresql_where=sa.text("telegram_chat_id != ''"))



def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index('uq_users_telegram_chat', sqlite_where=sa.text("telegram_chat_id != ''"), postgresql_where=sa.text("telegram_chat_id != ''"))

    op.drop_table('conversations')
