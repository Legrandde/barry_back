from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from db.base import Base
from db.session import engine


def test_migrations_match_models(client):
    """Les migrations Alembic produisent exactement le schéma des modèles.

    En cas d'échec : un modèle a changé sans migration. Générer la migration avec
    `uv run alembic revision --autogenerate -m "description"` puis la relire.
    """
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []
