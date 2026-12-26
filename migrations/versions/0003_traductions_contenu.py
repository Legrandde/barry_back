"""Colonne `translations` (contenu multilingue : en, wo, ff) sur les sections et les listes du site.

Une base créée avant Alembic a déjà reçu la colonne lors de son adoption (ajout des colonnes
manquantes) : l'ajout n'est fait que si la colonne est absente.

Revision ID: 0003_traductions_contenu
Revises: 0002_index_pays_analytics
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_traductions_contenu"
down_revision: str | Sequence[str] | None = "0002_index_pays_analytics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "sections",
    "projects",
    "services",
    "skill_categories",
    "experiences",
    "educations",
    "testimonials",
    "social_links",
)


def _has_column(table: str, column: str) -> bool:
    return any(col["name"] == column for col in sa.inspect(op.get_bind()).get_columns(table))


def upgrade() -> None:
    for table in TABLES:
        if _has_column(table, "translations"):
            continue
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.add_column(sa.Column("translations", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))


def downgrade() -> None:
    for table in TABLES:
        if not _has_column(table, "translations"):
            continue
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column("translations")
