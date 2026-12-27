"""check lab report states

Revision ID: 3befe152bcc8
Revises: ed93d1e63775
Create Date: 2026-12-27 14:04:59.630445

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3befe152bcc8'
down_revision: Union[str, Sequence[str], None] = 'ed93d1e63775'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Added by hand: autogenerate misses a CHECK on an existing table. Every
    # report so far was typed in, so confirmed with no draft, and both hold.
    op.create_check_constraint(
        op.f('ck_lab_reports_draft_only_when_extracted'),
        'lab_reports',
        "(status = 'extracted') = (parsed IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f('ck_lab_reports_unconfirmed_has_file'),
        'lab_reports',
        "status = 'confirmed' OR file_path IS NOT NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_lab_reports_unconfirmed_has_file'), 'lab_reports', type_='check')
    op.drop_constraint(op.f('ck_lab_reports_draft_only_when_extracted'), 'lab_reports', type_='check')
