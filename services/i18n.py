"""Contenu multilingue : le français est la langue de base, les traductions sont des surcharges partielles.

Une traduction a la même forme que le JSON public (camelCase). Tout champ absent, vide ou nul
retombe sur la valeur française.
"""

import logging
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ValidationError

from services.exceptions import InvalidDataError

logger = logging.getLogger("uvicorn.error")


class TranslationLang(StrEnum):
    """Langues de traduction (le français, langue de base, n'en fait pas partie)."""

    EN = "en"
    WO = "wo"  # wolof
    FF = "ff"  # pulaar / peul


SUPPORTED_LANGS = frozenset(TranslationLang)

# Champs d'un élément de liste qui ne se traduisent pas (identité, ordre, publication)
NON_TRANSLATABLE_FIELDS = frozenset({"id", "slug", "position", "isPublished", "updatedAt"})


def normalize_lang(lang: str | None) -> TranslationLang | None:
    """« en », « EN », « en-US » -> en ; français ou langue inconnue -> None (contenu de base)."""
    if not lang:
        return None
    primary = lang.strip().split("-")[0].split("_")[0].lower()
    return TranslationLang(primary) if primary in SUPPORTED_LANGS else None


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def deep_merge(base: Any, override: Any) -> Any:
    """Applique une surcharge sur une valeur de base.

    - dictionnaires : fusion récursive, les clés absentes de la base sont ignorées ;
    - listes : fusion élément par élément (par index) sur la longueur de la base,
      les éléments en trop de la surcharge sont ignorés ;
    - valeurs nulles ou chaînes vides : la valeur de base est conservée ;
    - types incompatibles (ex. un texte à la place d'une liste) : la valeur de base est conservée.
    """
    if _is_blank(override):
        return base
    if isinstance(base, dict):
        if not isinstance(override, dict):
            return base
        return {key: deep_merge(value, override[key]) if key in override else value for key, value in base.items()}
    if isinstance(base, list):
        if not isinstance(override, list):
            return base
        return [deep_merge(item, override[index]) if index < len(override) else item for index, item in enumerate(base)]
    if isinstance(override, dict | list):
        return base
    return override


def clean_override(override: Any, base: Any) -> Any:
    """Réduit une surcharge à ce qui modifie réellement la base (forme de la base, sans valeurs vides).

    Renvoie None si la surcharge n'apporte rien. Dans une liste, les éléments sans traduction
    sont conservés comme marqueurs (`{}` ou `null`) pour préserver les index.
    """
    if _is_blank(override):
        return None
    if isinstance(base, dict):
        if not isinstance(override, dict):
            return None
        cleaned = {}
        for key, value in override.items():
            if key in base and (kept := clean_override(value, base[key])) is not None:
                cleaned[key] = kept
        return cleaned or None
    if isinstance(base, list):
        if not isinstance(override, list):
            return None
        items = [clean_override(value, base[index]) for index, value in enumerate(override[: len(base)])]
        while items and items[-1] is None:
            items.pop()
        if not items:
            return None
        return [
            ({} if isinstance(base[index], dict) else None) if item is None else item
            for index, item in enumerate(items)
        ]
    if isinstance(override, dict | list):
        return None
    return override


def translation_for(translations: dict[str, Any] | None, lang: TranslationLang | None) -> dict[str, Any]:
    if lang is None or not translations:
        return {}
    override = translations.get(lang.value)
    return override if isinstance(override, dict) else {}


def localize[M: BaseModel](model: M, translations: dict[str, Any] | None, lang: TranslationLang | None) -> M:
    """Version traduite d'un contenu validé ; repli sur le français si la traduction n'est plus valide."""
    override = translation_for(translations, lang)
    if not override:
        return model
    merged = deep_merge(model.model_dump(by_alias=True, mode="json"), override)
    try:
        return type(model).model_validate(merged)
    except ValidationError:
        logger.warning("Traduction « %s » invalide pour %s : contenu français conservé.", lang, type(model).__name__)
        return model


def all_translations(translations: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Toutes les langues de traduction, `{}` pour celles qui n'ont pas encore de traduction."""
    return {lang.value: translation_for(translations, lang) for lang in TranslationLang}


def with_translation(
    translations: dict[str, Any] | None, lang: TranslationLang, override: dict[str, Any]
) -> dict[str, Any]:
    """Nouveau dictionnaire de traductions (copie, pour que SQLAlchemy détecte la modification)."""
    updated = {key: value for key, value in (translations or {}).items() if key != lang.value}
    if override:
        updated[lang.value] = override
    return updated


def validated_override(
    schema: type[BaseModel],
    base: dict[str, Any],
    override: dict[str, Any],
    *,
    exclude: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Nettoie une traduction et vérifie que le contenu traduit respecte le schéma (URL sûres, types...).

    `base` est le contenu français en camelCase ; les champs de `exclude` ne sont pas traduisibles.
    """
    translatable = {key: value for key, value in base.items() if key not in exclude}
    cleaned = clean_override(override, translatable) or {}
    try:
        schema.model_validate(deep_merge(base, cleaned))
    except ValidationError as exc:
        raise InvalidDataError(exc.errors(include_url=False, include_context=False)) from exc
    return cleaned
