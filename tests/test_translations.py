from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect

from db.init_db import _alembic_config
from services.i18n import clean_override, deep_merge


def test_deep_merge_rules():
    base = {"title": "Bonjour", "items": [{"label": "A", "value": 1}, {"label": "B", "value": 2}], "tags": ["x", "y"]}
    override = {
        "title": "  ",
        "inconnu": "ignoré",
        "items": [{"label": "A-en"}, None, {"label": "en trop"}],
        "tags": ["x-en"],
    }
    assert deep_merge(base, override) == {
        "title": "Bonjour",
        "items": [{"label": "A-en", "value": 1}, {"label": "B", "value": 2}],
        "tags": ["x-en", "y"],
    }
    # Types incompatibles : la valeur de base est conservée
    assert deep_merge({"tags": ["x"]}, {"tags": "texte"}) == {"tags": ["x"]}


def test_clean_override_keeps_list_indexes_and_drops_blanks():
    base = {"title": "T", "items": [{"label": "A"}, {"label": "B"}], "description": ""}
    override = {"title": "", "items": [{"label": ""}, {"label": "B-en"}, {"label": "C"}], "inconnu": "x"}
    assert clean_override(override, base) == {"items": [{}, {"label": "B-en"}]}
    assert clean_override({"title": None}, base) is None


def test_public_content_uses_overrides_with_french_fallback(client, auth_headers):
    res = client.put(
        "/api/admin/sections/hero/translations/en",
        json={"role": "Full-stack developer", "description": "", "greeting": None, "inconnu": "x"},
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json() == {"role": "Full-stack developer"}

    french = client.get("/api/public/content").json()
    english = client.get("/api/public/content", params={"lang": "en"}).json()
    assert english["hero"]["role"] == "Full-stack developer"
    # Champs vides ou absents : repli sur le français
    assert english["hero"]["description"] == french["hero"]["description"]
    assert english["hero"]["greeting"] == french["hero"]["greeting"]
    assert english["hero"]["firstName"] == "Alhassane"

    # fr, langue inconnue ou absente : contenu de base
    for lang in ("fr", "FR", "de", "", None):
        params = {"lang": lang} if lang else {}
        assert client.get("/api/public/content", params=params).json()["hero"]["role"] == french["hero"]["role"]
    # Variante régionale : en-US -> en
    assert client.get("/api/public/content", params={"lang": "en-US"}).json()["hero"]["role"] == "Full-stack developer"
    # Une autre langue n'est pas affectée
    assert client.get("/api/public/content", params={"lang": "wo"}).json()["hero"]["role"] == french["hero"]["role"]

    # Route publique d'une section
    section = client.get("/api/public/sections/hero", params={"lang": "en"})
    assert section.status_code == 200
    assert section.json()["role"] == "Full-stack developer"


def test_list_items_are_merged_element_wise(client, auth_headers):
    french = client.get("/api/public/content").json()["stats"]
    res = client.put(
        "/api/admin/sections/stats/translations/ff",
        json={"title": "E limoore", "items": [{"label": ""}, {"label": "Kliyaan"}]},
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json() == {"title": "E limoore", "items": [{}, {"label": "Kliyaan"}]}

    stats = client.get("/api/public/content", params={"lang": "ff"}).json()["stats"]
    assert stats["title"] == "E limoore"
    assert len(stats["items"]) == len(french["items"])
    assert stats["items"][0] == french["items"][0]
    assert stats["items"][1]["label"] == "Kliyaan"
    # Valeur numérique conservée
    assert stats["items"][1]["value"] == french["items"][1]["value"]


def test_collection_item_override_by_id(client, auth_headers):
    projects = client.get("/api/admin/projects", headers=auth_headers).json()
    target = projects[1]
    res = client.put(
        f"/api/admin/projects/{target['id']}/translations/en",
        json={"title": "English title", "slug": "autre-slug", "id": 999, "technologies": ["", "Lang-en"]},
        headers=auth_headers,
    )
    assert res.status_code == 200
    # Identité (id, slug...) non traduisible
    stored = res.json()
    assert stored["title"] == "English title"
    assert "slug" not in stored and "id" not in stored

    items = client.get("/api/public/content", params={"lang": "en"}).json()["projects"]["items"]
    by_id = {item["id"]: item for item in items}
    assert by_id[target["id"]]["title"] == "English title"
    assert by_id[target["id"]]["slug"] == target["slug"]
    assert by_id[projects[0]["id"]]["title"] == projects[0]["title"]

    detail = client.get(f"/api/public/projects/{target['slug']}", params={"lang": "en"})
    assert detail.status_code == 200
    assert detail.json()["title"] == "English title"
    assert client.get(f"/api/public/projects/{target['slug']}").json()["title"] == target["title"]

    # Lecture admin : toutes les langues, {} si non traduite
    translations = client.get(f"/api/admin/projects/{target['id']}/translations", headers=auth_headers).json()
    assert translations["en"]["title"] == "English title"
    assert translations["wo"] == {} and translations["ff"] == {}

    # Le contenu français n'est pas modifié
    assert client.get(f"/api/admin/projects/{target['id']}", headers=auth_headers).json()["title"] == target["title"]

    # Un objet vide supprime la traduction
    assert client.put(f"/api/admin/projects/{target['id']}/translations/en", json={}, headers=auth_headers).json() == {}
    translations = client.get(f"/api/admin/projects/{target['id']}/translations", headers=auth_headers).json()
    assert translations["en"] == {}


def test_social_link_translation_in_contact_socials(client, auth_headers):
    social = client.get("/api/admin/social-links", headers=auth_headers).json()[0]
    res = client.put(
        f"/api/admin/social-links/{social['id']}/translations/wo",
        json={"label": "Label wolof"},
        headers=auth_headers,
    )
    assert res.status_code == 200
    socials = client.get("/api/public/content", params={"lang": "wo"}).json()["contact"]["socials"]
    assert {item["id"]: item for item in socials}[social["id"]]["label"] == "Label wolof"


def test_unsupported_lang_and_unknown_item(client, auth_headers):
    for lang in ("fr", "de", "xx"):
        res = client.put(f"/api/admin/sections/hero/translations/{lang}", json={"role": "X"}, headers=auth_headers)
        assert res.status_code == 422
    assert client.put("/api/admin/projects/99999/translations/en", json={}, headers=auth_headers).status_code == 404
    assert client.get("/api/admin/projects/99999/translations", headers=auth_headers).status_code == 404


def test_invalid_merged_value_is_rejected(client, auth_headers):
    res = client.put(
        "/api/admin/sections/hero/translations/en",
        json={"ctaHref": "javascript:alert(1)"},
        headers=auth_headers,
    )
    assert res.status_code == 422
    social = client.get("/api/admin/social-links", headers=auth_headers).json()[0]
    res = client.put(
        f"/api/admin/social-links/{social['id']}/translations/en",
        json={"url": "javascript:alert(1)"},
        headers=auth_headers,
    )
    assert res.status_code == 422
    res = client.put("/api/admin/sections/theme/translations/en", json={"accentColor": "rouge"}, headers=auth_headers)
    assert res.status_code == 422
    # Rien n'a été enregistré
    assert client.get("/api/admin/sections/hero/translations", headers=auth_headers).json()["en"] == {}


def test_section_translations_read(client, auth_headers):
    assert client.get("/api/admin/sections/about/translations", headers=auth_headers).json() == {
        "en": {},
        "wo": {},
        "ff": {},
    }
    client.put("/api/admin/sections/about/translations/wo", json={"title": "Ma ngi tudd"}, headers=auth_headers)
    assert client.get("/api/admin/sections/about/translations", headers=auth_headers).json()["wo"] == {
        "title": "Ma ngi tudd"
    }


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/admin/sections/hero/translations"),
        ("put", "/api/admin/sections/hero/translations/en"),
        ("get", "/api/admin/projects/1/translations"),
        ("put", "/api/admin/projects/1/translations/en"),
    ],
)
def test_admin_translation_routes_require_auth(client, method, path):
    kwargs = {"json": {"role": "x"}} if method == "put" else {}
    assert getattr(client, method)(path, **kwargs).status_code == 401


def test_upgrade_from_revision_0002_adds_translations(tmp_path: Path):
    """Une base déjà au schéma 0002 reçoit la colonne `translations` sur toutes les tables traduisibles."""
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    config = _alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0002_index_pays_analytics")
        assert "translations" not in {col["name"] for col in inspect(connection).get_columns("sections")}
        connection.exec_driver_sql(
            "INSERT INTO sections (key, content, is_visible, created_at, updated_at) "
            "VALUES ('hero', '{}', 1, '2026-01-01', '2026-01-01')"
        )
        command.upgrade(config, "head")
        inspector = inspect(connection)
        for table in ("sections", "projects", "services", "skill_categories", "experiences", "educations"):
            assert "translations" in {col["name"] for col in inspector.get_columns(table)}
        for table in ("testimonials", "social_links"):
            assert "translations" in {col["name"] for col in inspector.get_columns(table)}
        value = connection.exec_driver_sql("SELECT translations FROM sections WHERE key = 'hero'").scalar()
        assert value == "{}"
    engine.dispose()
