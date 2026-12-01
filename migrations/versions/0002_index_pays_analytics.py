"""Index sur analytics_events.country, absent des bases créées avant Alembic.

L'ancien mécanisme de mise à niveau n'ajoutait que des colonnes, jamais d'index.
Sur une base neuve, l'index existe déjà (schéma initial) : l'opération est sans effet.

Revision ID: 0002_index_pays_analytics
Revises: 0001_schema_initial
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_index_pays_analytics"
down_revision: str | Sequence[str] | None = "0001_schema_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_analytics_events_country", "analytics_events", ["country"], if_not_exists=True)


def downgrade() -> None:
    # L'index fait partie du schéma initial : rien à annuler.
    pass
