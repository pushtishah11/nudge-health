"""let a red-flagged message hold a draft

Revision ID: 713e0b3031b7
Revises: 3befe152bcc8
Create Date: 2026-12-28 20:30:51.122136

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '713e0b3031b7'
down_revision: Union[str, Sequence[str], None] = '3befe152bcc8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Written by hand: autogenerate doesn't see a CHECK change. A red flag
    # still gets the doctor reply first, but its message is drafted too, so
    # the person can log it.
    op.drop_constraint(op.f('ck_messages_red_flag_no_draft'), 'messages', type_='check')


def downgrade() -> None:
    """Downgrade schema."""
    # Fails while any red-flagged message holds a draft: going back would
    # mean throwing away what the person chose to log.
    op.create_check_constraint(
        op.f('ck_messages_red_flag_no_draft'),
        'messages',
        'red_flag IS NULL OR parsed IS NULL',
    )
