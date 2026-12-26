from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, text
from sqlalchemy.orm import Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OrderedMixin:
    """Éléments d'une liste affichée sur le site : ordonnables et masquables."""

    position: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)


class TranslatableMixin:
    """Traductions du contenu (le français est la langue de base).

    Forme : {"en": {...}, "wo": {...}, "ff": {...}}, chaque traduction étant une surcharge
    partielle en camelCase, de même forme que le JSON public.
    """

    translations: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, server_default=text("'{}'"))
