import pytest

from tests.conftest import ADMIN_CREDENTIALS


def test_login_and_me(client):
    res = client.post("/api/auth/login", data=ADMIN_CREDENTIALS)
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


def test_login_invalid_credentials(client):
    res = client.post("/api/auth/login", data={"username": "admin", "password": "wrong"})
    assert res.status_code == 401


def test_admin_route_requires_auth(client):
    assert client.get("/api/admin/sections").status_code == 401
    assert client.get("/api/admin/projects").status_code == 401
    assert client.get("/api/admin/messages").status_code == 401
    assert client.get("/api/admin/analytics/summary").status_code == 401


def test_change_password(client, auth_headers):
    res = client.put(
        "/api/auth/password",
        json={"currentPassword": "test-password", "newPassword": "new-secure-password"},
        headers=auth_headers,
    )
    assert res.status_code == 204

    assert client.post("/api/auth/login", data=ADMIN_CREDENTIALS).status_code == 401
    assert (
        client.post("/api/auth/login", data={"username": "admin", "password": "new-secure-password"}).status_code == 200
    )


def test_change_username_returns_new_token(client, auth_headers):
    res = client.put(
        "/api/auth/username",
        json={"currentPassword": "test-password", "newUsername": "barry_admin"},
        headers=auth_headers,
    )
    assert res.status_code == 200
    new_token = res.json()["access_token"]

    # L'ancien token ne fonctionne plus
    assert client.get("/api/auth/me", headers=auth_headers).status_code == 401
    # Le nouveau token fonctionne
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "barry_admin"


class _FakeClock:
    """Horloge figée pour la TOTP : chaque code doit appartenir à un pas de 30 s différent."""

    def __init__(self, start: float = 1_800_000_000.0):
        self.now = start

    def time(self) -> float:
        return self.now

    def advance_step(self) -> None:
        self.now += 30


@pytest.fixture
def totp_clock(monkeypatch):
    import types

    import core.totp

    clock = _FakeClock()
    monkeypatch.setattr(core.totp, "time", types.SimpleNamespace(time=clock.time))
    return clock


def test_two_factor_auth_full_lifecycle(client, auth_headers, totp_clock):
    from core.totp import totp_at

    def code(secret: str) -> str:
        return totp_at(secret, totp_clock.now)

    # Initialement désactivée
    assert client.get("/api/auth/me", headers=auth_headers).json()["totpEnabled"] is False

    # Setup 2FA
    setup = client.post("/api/auth/2fa/setup", headers=auth_headers)
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["otpauthUri"].startswith("otpauth://totp/")

    # Mauvais code refusé à l'activation
    assert client.post("/api/auth/2fa/enable", json={"code": "000000"}, headers=auth_headers).status_code == 422

    # Bon code active la 2FA
    assert client.post("/api/auth/2fa/enable", json={"code": code(secret)}, headers=auth_headers).status_code == 204
    assert client.get("/api/auth/me", headers=auth_headers).json()["totpEnabled"] is True

    # Connexion demande désormais la 2FA et ne donne pas d'access_token
    step1 = client.post("/api/auth/login", data=ADMIN_CREDENTIALS)
    assert step1.status_code == 200
    body = step1.json()
    assert body["requires_2fa"] is True
    assert body["challenge_token"]
    assert body["access_token"] == ""

    # Le challenge_token ne peut PAS accéder aux routes admin
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['challenge_token']}"}).status_code == 401

    # Le code déjà utilisé pour l'activation ne peut pas être rejoué
    replay = client.post(
        "/api/auth/verify-2fa",
        json={"challengeToken": body["challenge_token"], "code": code(secret)},
    )
    assert replay.status_code == 422

    # Validation étape 2 avec un nouveau code TOTP -> vrai access_token
    totp_clock.advance_step()
    step2 = client.post(
        "/api/auth/verify-2fa",
        json={"challengeToken": body["challenge_token"], "code": code(secret)},
    )
    assert step2.status_code == 200
    final_token = step2.json()["access_token"]
    assert final_token
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {final_token}"}).status_code == 200

    # Une 2FA active ne peut pas être réinitialisée avec un simple token (il faut la désactiver)
    final_headers = {"Authorization": f"Bearer {final_token}"}
    assert client.post("/api/auth/2fa/setup", headers=final_headers).status_code == 409

    # Désactivation de la 2FA
    totp_clock.advance_step()
    dis = client.post(
        "/api/auth/2fa/disable",
        json={"currentPassword": "test-password", "code": code(secret)},
        headers={"Authorization": f"Bearer {final_token}"},
    )
    assert dis.status_code == 204
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {final_token}"}).json()["totpEnabled"] is False


def test_security_hardening_jwt_revocation_headers_and_rate_limit(client, auth_headers):
    # En-têtes de sécurité HTTP présents
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert health.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    # Rejet des URLs javascript:
    bad_url = client.patch("/api/admin/sections/hero", json={"image": "javascript:alert(1)"}, headers=auth_headers)
    assert bad_url.status_code == 422

    # Le changement de mot de passe révoque immédiatement l'ancien JWT
    res = client.put(
        "/api/auth/password",
        json={"currentPassword": "test-password", "newPassword": "new-secure-password-2026"},
        headers=auth_headers,
    )
    assert res.status_code == 204
    assert client.get("/api/auth/me", headers=auth_headers).status_code == 401

    # Rate-limit sur /api/auth/login (auth_headers a déjà consommé 1 tentative, 9 autres passent, la 11e renvoie 429)
    for _ in range(9):
        attempt = client.post("/api/auth/login", data={"username": "admin", "password": "wrong"})
        assert attempt.status_code == 401
    blocked = client.post("/api/auth/login", data={"username": "admin", "password": "wrong"})
    assert blocked.status_code == 429


def test_verify_2fa_is_limited_per_account(client, auth_headers, totp_clock):
    """Changer d'IP (X-Forwarded-For) ne permet pas de deviner le code 2FA plus vite."""
    from core.totp import totp_at

    secret = client.post("/api/auth/2fa/setup", headers=auth_headers).json()["secret"]
    enable = client.post("/api/auth/2fa/enable", json={"code": totp_at(secret, totp_clock.now)}, headers=auth_headers)
    assert enable.status_code == 204
    challenge = client.post("/api/auth/login", data=ADMIN_CREDENTIALS).json()["challenge_token"]

    statuses = [
        client.post(
            "/api/auth/verify-2fa",
            json={"challengeToken": challenge, "code": "000000"},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        ).status_code
        for i in range(6)
    ]
    assert statuses[:5] == [422] * 5
    assert statuses[5] == 429


def test_rate_limit_ignores_spoofed_forwarded_for(client, monkeypatch):
    """Seule l'entrée ajoutée par notre proxy compte : le début de X-Forwarded-For est ignoré."""
    from core.config import settings

    monkeypatch.setattr(settings, "trusted_proxy_count", 1)
    statuses = [
        client.post(
            "/api/auth/login",
            data={"username": "admin", "password": "wrong"},
            headers={"X-Forwarded-For": f"198.51.100.{i}, 192.0.2.10"},
        ).status_code
        for i in range(11)
    ]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429


def test_safe_url_rejects_obfuscated_javascript(client, auth_headers):
    for href in ("java\tscript:alert(1)", " JaVaScRiPt:alert(1)", "java\nscript:alert(1)"):
        res = client.patch("/api/admin/sections/hero", json={"ctaHref": href}, headers=auth_headers)
        assert res.status_code == 422, href
    ok = client.patch("/api/admin/sections/hero", json={"ctaHref": "#projets"}, headers=auth_headers)
    assert ok.status_code == 200


CSRF = {"X-Requested-With": "XMLHttpRequest"}


def test_login_sets_httponly_cookie_session(client):
    res = client.post("/api/auth/login", data=ADMIN_CREDENTIALS)
    cookie = res.headers["set-cookie"]
    assert "barry_admin_session=" in cookie
    assert "HttpOnly" in cookie
    assert "Path=/api" in cookie
    assert "samesite=lax" in cookie.lower()

    # Le cookie suffit, accompagné de l'en-tête anti-CSRF
    assert client.get("/api/auth/me", headers=CSRF).json()["username"] == "admin"


def test_cookie_session_requires_csrf_header_and_allowed_origin(client):
    client.post("/api/auth/login", data=ADMIN_CREDENTIALS)
    # Sans l'en-tête (formulaire ou image d'un site tiers), le cookie est ignoré
    assert client.get("/api/auth/me").status_code == 401
    assert client.patch("/api/admin/sections/hero", json={"ctaHref": "#x"}).status_code == 401
    # Origine non autorisée
    evil = {**CSRF, "Origin": "https://evil.example"}
    assert client.get("/api/auth/me", headers=evil).status_code == 401
    # Origine autorisée
    allowed = {**CSRF, "Origin": "http://localhost:5173"}
    assert client.get("/api/auth/me", headers=allowed).status_code == 200


def test_logout_clears_cookie(client):
    client.post("/api/auth/login", data=ADMIN_CREDENTIALS)
    res = client.post("/api/auth/logout", headers=CSRF)
    assert res.status_code == 204
    assert 'barry_admin_session=""' in res.headers["set-cookie"] or "Max-Age=0" in res.headers["set-cookie"]
    assert client.get("/api/auth/me", headers=CSRF).status_code == 401


def test_cross_site_cookie_is_secure_and_partitioned(client, monkeypatch):
    from core.config import settings

    monkeypatch.setattr(settings, "auth_cookie_samesite", "none")
    cookie = client.post("/api/auth/login", data=ADMIN_CREDENTIALS).headers["set-cookie"]
    assert "samesite=none" in cookie.lower()
    assert "Secure" in cookie
    assert "Partitioned" in cookie


def test_cors_allows_credentials_and_csrf_header(client):
    res = client.options(
        "/api/auth/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-requested-with",
        },
    )
    assert res.status_code == 200
    assert res.headers["access-control-allow-credentials"] == "true"
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"
