"""watch modes: the main setting on user_settings, and folder_watch for single folders

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-20 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op


revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('user_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('watch_mode', sa.String(length=16), server_default='auto', nullable=False))
    op.create_table(
        'folder_watch',
        sa.Column('account_id', sa.Uuid(), nullable=False),
        sa.Column('folder', sa.String(length=1024), nullable=False),
        sa.Column('mode', sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], onupdate='CASCADE', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('account_id', 'folder'),
    )
# end def


def downgrade() -> None:
    op.drop_table('folder_watch')
    with op.batch_alter_table('user_settings', schema=None) as batch_op:
        batch_op.drop_column('watch_mode')
# end def
