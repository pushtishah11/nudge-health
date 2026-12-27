"""add lab result line

Revision ID: ed93d1e63775
Revises: 31a2b6b165d8
Create Date: 2026-12-27 13:00:00.149237

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ed93d1e63775'
down_revision: Union[str, Sequence[str], None] = '31a2b6b165d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # No default: nothing has written lab results yet, so there are no rows
    # to fill in, and every new result must say where it sits on its report.
    op.add_column('lab_results', sa.Column('line', sa.Integer(), nullable=False))
    op.create_unique_constraint(op.f('uq_lab_results_report_id_line'), 'lab_results', ['report_id', 'line'])
    # Added by hand: autogenerate misses a CHECK on an existing table.
    op.create_check_constraint(op.f('ck_lab_results_line_not_negative'), 'lab_results', 'line >= 0')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_lab_results_line_not_negative'), 'lab_results', type_='check')
    op.drop_constraint(op.f('uq_lab_results_report_id_line'), 'lab_results', type_='unique')
    op.drop_column('lab_results', 'line')
