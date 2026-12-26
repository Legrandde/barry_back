from sqlalchemy.orm import Session

from schemas.content import (
    ContactContent,
    FormationContent,
    ParcoursContent,
    ProjectsContent,
    ServicesContent,
    SiteContent,
    SkillsContent,
    TestimonialsContent,
)
from schemas.education import EducationRead
from schemas.experience import ExperienceRead
from schemas.project import ProjectRead
from schemas.sections import SectionKey
from schemas.service import ServiceRead
from schemas.skill_category import SkillCategoryRead
from schemas.social_link import SocialLinkRead
from schemas.testimonial import TestimonialRead
from services import collections, i18n
from services import sections as sections_service
from services.i18n import TranslationLang


def _section(db: Session, key: SectionKey, lang: TranslationLang | None) -> dict:
    return sections_service.get_content(db, key, lang).model_dump()


def _published[T](
    db: Session, service: collections.CollectionService, schema: type[T], lang: TranslationLang | None
) -> list[T]:
    return [
        i18n.localize(schema.model_validate(item), item.translations, lang)
        for item in service.list(db, published_only=True)
    ]


def _apply_visitor_localization(
    site: dict,
    contact: dict,
    cta: dict,
    visitor_country: str | None,
) -> tuple[dict, dict, dict]:
    """Adapte le numéro et la localisation pour les visiteurs situés au Sénégal (SN)."""
    if (visitor_country or "").upper() != "SN":
        return site, contact, cta

    sn_phone = site.get("senegal_phone")
    sn_location = site.get("senegal_location")
    sn_whatsapp = site.get("senegal_whatsapp_number")

    site = dict(site)
    contact = dict(contact)
    cta = dict(cta)

    if sn_phone:
        site["phone"] = sn_phone
        contact["phone"] = sn_phone
    if sn_location:
        site["location"] = sn_location
        contact["location"] = sn_location
    if sn_whatsapp:
        site["whatsapp_number"] = sn_whatsapp
        if str(cta.get("secondary_cta_href", "")).startswith("tel:"):
            cta["secondary_cta_href"] = f"tel:+{sn_whatsapp}"
    elif sn_phone and str(cta.get("secondary_cta_href", "")).startswith("tel:"):
        cta["secondary_cta_href"] = f"tel:{sn_phone.replace(' ', '')}"

    return site, contact, cta


def get_site_content(
    db: Session, *, visitor_country: str | None = None, lang: TranslationLang | None = None
) -> SiteContent:
    """Assemble tout le contenu publié du portfolio en une seule réponse.

    Avec `lang`, chaque section et chaque élément de liste est traduit (repli sur le français
    pour tout champ non traduit), avant l'adaptation au pays du visiteur.
    """
    site_data = _section(db, SectionKey.SITE, lang)
    contact_data = _section(db, SectionKey.CONTACT, lang)
    cta_data = _section(db, SectionKey.CTA, lang)
    site_data, contact_data, cta_data = _apply_visitor_localization(site_data, contact_data, cta_data, visitor_country)

    return SiteContent(
        visibility=sections_service.visibility_map(db),
        theme=_section(db, SectionKey.THEME, lang),
        site=site_data,
        hero=_section(db, SectionKey.HERO, lang),
        about=_section(db, SectionKey.ABOUT, lang),
        services=ServicesContent(
            **_section(db, SectionKey.SERVICES, lang),
            items=_published(db, collections.services, ServiceRead, lang),
        ),
        skills=SkillsContent(
            **_section(db, SectionKey.SKILLS, lang),
            categories=_published(db, collections.skill_categories, SkillCategoryRead, lang),
        ),
        stats=_section(db, SectionKey.STATS, lang),
        parcours=ParcoursContent(
            **_section(db, SectionKey.PARCOURS, lang),
            items=_published(db, collections.experiences, ExperienceRead, lang),
        ),
        formation=FormationContent(
            **_section(db, SectionKey.FORMATION, lang),
            items=_published(db, collections.educations, EducationRead, lang),
        ),
        process=_section(db, SectionKey.PROCESS, lang),
        projects=ProjectsContent(
            **_section(db, SectionKey.PROJECTS, lang),
            items=_published(db, collections.projects, ProjectRead, lang),
        ),
        testimonials=TestimonialsContent(
            **_section(db, SectionKey.TESTIMONIALS, lang),
            items=_published(db, collections.testimonials, TestimonialRead, lang),
        ),
        contact=ContactContent(
            **contact_data,
            socials=_published(db, collections.social_links, SocialLinkRead, lang),
        ),
        cta=cta_data,
    )
