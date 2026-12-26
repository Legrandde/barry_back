from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response

from core.client_ip import get_client_ip
from core.deps import DbSession
from schemas.content import SiteContent
from schemas.project import ProjectRead
from schemas.sections import SectionKey
from services import collections, content, geo, i18n
from services import sections as sections_service

router = APIRouter(prefix="/api/public", tags=["Site public"])

# Langue du contenu : fr (base) par défaut ; une langue inconnue renvoie le contenu français
Lang = Annotated[
    str | None,
    Query(max_length=20, description="Langue du contenu : fr (par défaut), en, wo (wolof) ou ff (pulaar)"),
]


def _visitor_country(request: Request) -> str | None:
    ip = get_client_ip(request)
    loc = geo.locate(ip)
    if loc["country"]:
        return loc["country"]
    proxy = request.headers.get("cf-ipcountry") or request.headers.get("x-vercel-ip-country")
    if proxy:
        clean = proxy.strip().upper()
        if len(clean) == 2 and clean.isalpha() and clean not in {"XX", "T1"}:
            return clean
    return None


@router.get("/content", response_model=SiteContent)
def get_site_content(request: Request, response: Response, db: DbSession, lang: Lang = None):
    """Tout le contenu publié du portfolio, en un seul appel (traduit, adapté au pays du visiteur)."""
    response.headers["Cache-Control"] = "private, no-store"
    return content.get_site_content(db, visitor_country=_visitor_country(request), lang=i18n.normalize_lang(lang))


@router.get("/sections/{key}")
def get_section(key: SectionKey, db: DbSession, lang: Lang = None) -> dict[str, Any]:
    section = sections_service.get_visible_content(db, key, i18n.normalize_lang(lang))
    return section.model_dump(by_alias=True, mode="json")


@router.get("/projects/{slug}", response_model=ProjectRead)
def get_project(slug: str, db: DbSession, lang: Lang = None):
    project = collections.projects.get_published_by_slug(db, slug)
    return i18n.localize(ProjectRead.model_validate(project), project.translations, i18n.normalize_lang(lang))
