from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from core.auth_cookie import clear_auth_cookie, set_auth_cookie
from core.deps import CurrentAdmin, DbSession
from core.rate_limit import check_rate_limit, rate_limit
from core.security import (
    create_2fa_challenge_token,
    create_access_token,
    decode_2fa_challenge_token,
)
from schemas.auth import (
    AdminRead,
    PasswordChange,
    Token,
    TwoFactorCodePayload,
    TwoFactorDisablePayload,
    TwoFactorSetupRead,
    TwoFactorVerifyPayload,
    UsernameChange,
)
from services import auth as auth_service

router = APIRouter(prefix="/api/auth", tags=["Authentification"])


@router.post(
    "/login",
    response_model=Token,
    dependencies=[Depends(rate_limit("login", max_requests=10, window_seconds=60))],
)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession, response: Response):
    admin = auth_service.authenticate(db, form.username, form.password)
    if admin is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiant ou mot de passe incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if admin.totp_enabled and admin.totp_secret:
        challenge = create_2fa_challenge_token(admin.username, admin.token_version)
        return Token(requires_2fa=True, challenge_token=challenge)
    token, expires_in = create_access_token(admin.username, admin.token_version)
    set_auth_cookie(response, token, expires_in)
    return Token(access_token=token, expires_in=expires_in, requires_2fa=False)


@router.post(
    "/verify-2fa",
    response_model=Token,
    dependencies=[Depends(rate_limit("verify-2fa", max_requests=5, window_seconds=60))],
)
def verify_2fa(payload: TwoFactorVerifyPayload, db: DbSession, response: Response):
    """Étape 2 de la connexion : valide le code à 6 chiffres et renvoie le vrai token d'accès."""
    decoded = decode_2fa_challenge_token(payload.challenge_token)
    if not decoded:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session 2FA expirée. Veuillez vous reconnecter.",
        )
    username, token_version = decoded
    # Limite par compte, indépendante de l'IP : empêche de deviner le code depuis plusieurs adresses
    check_rate_limit("verify-2fa-user", username, max_requests=5, window_seconds=300)
    admin = auth_service.verify_2fa_for_username(db, username, token_version, payload.code)
    token, expires_in = create_access_token(admin.username, admin.token_version)
    set_auth_cookie(response, token, expires_in)
    return Token(access_token=token, expires_in=expires_in, requires_2fa=False)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response):
    """Supprime le cookie de session (aucune authentification requise : sans effet si déjà déconnecté)."""
    clear_auth_cookie(response)


@router.get("/me", response_model=AdminRead)
def me(admin: CurrentAdmin):
    return admin


@router.put(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit("password-change", max_requests=5, window_seconds=300))],
)
def change_password(payload: PasswordChange, admin: CurrentAdmin, db: DbSession):
    auth_service.change_password(db, admin, payload.current_password, payload.new_password)


@router.put(
    "/username",
    response_model=Token,
    dependencies=[Depends(rate_limit("username-change", max_requests=5, window_seconds=300))],
)
def change_username(payload: UsernameChange, admin: CurrentAdmin, db: DbSession, response: Response):
    """Le token porte l'identifiant : un nouveau token est renvoyé, l'ancien devient invalide."""
    auth_service.change_username(db, admin, payload.current_password, payload.new_username)
    token, expires_in = create_access_token(admin.username, admin.token_version)
    set_auth_cookie(response, token, expires_in)
    return Token(access_token=token, expires_in=expires_in)


@router.post("/2fa/setup", response_model=TwoFactorSetupRead)
def setup_2fa(admin: CurrentAdmin, db: DbSession):
    """Génère un secret TOTP et l'URI QR code à scanner dans Google Authenticator / Authy."""
    secret, otpauth_uri = auth_service.setup_2fa(db, admin)
    return TwoFactorSetupRead(secret=secret, otpauth_uri=otpauth_uri)


@router.post("/2fa/enable", status_code=status.HTTP_204_NO_CONTENT)
def enable_2fa(payload: TwoFactorCodePayload, admin: CurrentAdmin, db: DbSession):
    """Active la 2FA après vérification du premier code à 6 chiffres."""
    auth_service.enable_2fa(db, admin, payload.code)


@router.post(
    "/2fa/disable",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit("2fa-disable", max_requests=5, window_seconds=300))],
)
def disable_2fa(payload: TwoFactorDisablePayload, admin: CurrentAdmin, db: DbSession):
    """Désactive la 2FA (requiert le mot de passe actuel et un code 2FA valide)."""
    auth_service.disable_2fa(db, admin, payload.current_password, payload.code)
