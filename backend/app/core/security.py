from datetime import datetime, timezone
from secrets import compare_digest
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from app.core.config import Settings
from app.models.auth import MemberProfile, SessionClaims

JWT_ALGORITHM = "HS256"
SESSION_LIFETIME_SECONDS = 8 * 60 * 60
REQUIRED_CLAIMS = ["sub", "projects", "role", "iat", "exp"]

bearer = HTTPBearer(bearerFormat="JWT", scheme_name="BearerJWT", auto_error=False)
integration_header = APIKeyHeader(
    name="X-Integration-Secret", scheme_name="IntegrationSecret", auto_error=False
)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


AppSettings = Annotated[Settings, Depends(get_settings)]


def signing_key(settings: Settings) -> str:
    if len(settings.jwt_secret_key.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Firma de sesiones no disponible.")
    return settings.jwt_secret_key


def issue_access_token(profile: MemberProfile, settings: Settings) -> str:
    issued_at = int(datetime.now(timezone.utc).timestamp())
    return jwt.encode(
        {
            "sub": profile.member_id,
            "projects": profile.projects,
            "role": profile.role.value,
            "iat": issued_at,
            "exp": issued_at + SESSION_LIFETIME_SECONDS,
        },
        signing_key(settings),
        algorithm=JWT_ALGORITHM,
    )


def current_session(
    token: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    settings: AppSettings,
) -> SessionClaims:
    unauthorized = HTTPException(
        status_code=401,
        detail="Se requiere un JWT válido.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if token is None:
        raise unauthorized

    try:
        payload = jwt.decode(
            token.credentials,
            signing_key(settings),
            algorithms=[JWT_ALGORITHM],
            options={"require": REQUIRED_CLAIMS},
        )
        claims = SessionClaims.model_validate(payload)
    except (jwt.InvalidTokenError, ValidationError, TypeError, OverflowError):
        raise unauthorized from None
    if not 0 < claims.exp - claims.iat <= SESSION_LIFETIME_SECONDS:
        raise unauthorized
    return claims


AuthenticatedSession = Annotated[SessionClaims, Depends(current_session)]


def verify_project_access(project_id: str, session: AuthenticatedSession) -> SessionClaims:
    if project_id not in session.projects:
        raise HTTPException(status_code=403, detail="Acceso al proyecto denegado.")
    return session


def verify_integration_secret(
    provided: Annotated[str | None, Security(integration_header)], settings: AppSettings
) -> None:
    if provided is None:
        raise HTTPException(
            status_code=401,
            detail="Se requiere X-Integration-Secret.",
            headers={"WWW-Authenticate": "APIKey"},
        )
    if not settings.integration_secret:
        raise HTTPException(status_code=503, detail="Autenticación de integración no disponible.")
    if not compare_digest(provided.encode("utf-8"), settings.integration_secret.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Acceso de integración denegado.")
