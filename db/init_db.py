from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateColumn

import models  # noqa: F401  (enregistre toutes les tables dans Base.metadata)
from core.config import BASE_DIR, settings
from db import seed_data
from db.base import Base
from db.session import SessionLocal, engine
from models import (
    Education,
    Experience,
    Project,
    Section,
    ServiceItem,
    SkillCategory,
    SocialLink,
    Testimonial,
)
from schemas.sections import SECTION_SCHEMAS
from services.analytics import purge_old_events
from services.auth import ensure_admin
from services.media import reset_interrupted_compressions
from services.prospects import migrate_legacy_documents


def seed_content(db: Session) -> None:
    first_run = not db.scalar(select(func.count()).select_from(Section))

    # Les sections manquantes sont toujours créées (utile si une nouvelle section est ajoutée au site)
    existing = set(db.scalars(select(Section.key)))
    for key, content in seed_data.SECTIONS.items():
        if key.value not in existing:
            validated = SECTION_SCHEMAS[key].model_validate(content)
            db.add(Section(key=key.value, content=validated.model_dump(mode="json")))

    # Les listes ne sont remplies qu'au tout premier démarrage, pour ne jamais recréer
    # des éléments que l'admin aurait volontairement supprimés.
    if first_run:
        for model, rows in (
            (ServiceItem, seed_data.SERVICES),
            (SkillCategory, seed_data.SKILL_CATEGORIES),
            (Experience, seed_data.EXPERIENCES),
            (Education, seed_data.EDUCATIONS),
            (Project, seed_data.PROJECTS),
            (Testimonial, seed_data.TESTIMONIALS),
            (SocialLink, seed_data.SOCIAL_LINKS),
        ):
            for position, row in enumerate(rows):
                db.add(model(**row, position=position))


# Première migration Alembic : correspond au schéma tel qu'il existait avant l'adoption d'Alembic
BASELINE_REVISION = "0001_schema_initial"


def _alembic_config() -> Config:
    config = Config(str(BASE_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BASE_DIR / "migrations"))
    config.attributes["configure_logger"] = False  # garde la configuration des logs d'uvicorn
    return config


def _adopt_legacy_database(config: Config) -> None:
    """Base créée avant Alembic (create_all) : la met à niveau puis la marque au schéma initial."""
    Base.metadata.create_all(bind=engine)
    _add_missing_columns()
    command.stamp(config, BASELINE_REVISION)


def run_migrations() -> None:
    """Applique les migrations Alembic en attente (crée le schéma sur une base vide)."""
    config = _alembic_config()
    inspector = inspect(engine)
    if not inspector.has_table("alembic_version") and inspector.has_table("admins"):
        _adopt_legacy_database(config)
    command.upgrade(config, "head")


def _add_missing_columns() -> None:
    """Ancienne mise à niveau sans Alembic : ajoute les colonnes absentes des tables existantes."""
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing:
                    ddl = CreateColumn(column).compile(dialect=engine.dialect)
                    connection.exec_driver_sql(f"ALTER TABLE {table.name} ADD COLUMN {ddl}")


def init_db() -> None:
    run_migrations()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    migrate_legacy_documents()
    with SessionLocal() as db:
        ensure_admin(db, settings.admin_username, settings.admin_password)
        seed_content(db)
        purge_old_events(db)
        reset_interrupted_compressions(db)
        db.commit()
