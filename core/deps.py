from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.auth_cookie import read_auth_cookie
from core.security import decode_access_token
from db.session import get_db
from models import Admin

# Le header Authorization reste accepté (Swagger, scripts) ; le front utilise le cookie httpOnly.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def get_current_admin(
    request: Request,
    bearer: Annotated[str | None, Depends(oauth2_scheme)],
    db: DbSession,
) -> Admin:
    token = bearer or read_auth_cookie(request)
    decoded = decode_access_token(token) if token else None
    admin = db.scalar(select(Admin).where(Admin.username == decoded[0])) if decoded else None
    if admin is None or decoded is None or admin.token_version != decoded[1]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalide ou expirée. Veuillez vous reconnecter.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return admin


CurrentAdmin = Annotated[Admin, Depends(get_current_admin)]
