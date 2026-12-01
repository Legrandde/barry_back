"""Cookie de session admin (httpOnly) et protection CSRF associée."""

from fastapi import Request, Response

from core.config import settings

# En-tête que le front ajoute à chaque appel admin. Un formulaire ou une image d'un autre site ne peut
# pas l'envoyer, et une requête fetch qui l'ajoute déclenche une vérification CORS (preflight) que
# seules les origines de CORS_ORIGINS passent : c'est la protection CSRF du cookie.
CSRF_HEADER = "X-Requested-With"
COOKIE_PATH = "/api"


def set_auth_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(
        settings.auth_cookie_name,
        token,
        max_age=max_age,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.cookie_samesite,
        partitioned=settings.cookie_samesite == "none",
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        settings.auth_cookie_name,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.cookie_samesite,
        partitioned=settings.cookie_samesite == "none",
    )


def read_auth_cookie(request: Request) -> str | None:
    """Renvoie le token du cookie seulement si la requête vient bien du front autorisé."""
    token = request.cookies.get(settings.auth_cookie_name)
    if not token or not request.headers.get(CSRF_HEADER):
        return None
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        return None
    return token
