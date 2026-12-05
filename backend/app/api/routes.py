from secrets import compare_digest
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError

from app.core.database import Database
from app.core.security import (
    SESSION_LIFETIME_SECONDS,
    AppSettings,
    AuthenticatedSession,
    current_session,
    issue_access_token,
    verify_integration_secret,
    verify_project_access,
)
from app.models.auth import DemoSessionRequest, DemoSessionResponse, MemberProfile
from app.models.topology import ProjectTopology
from app.services.ai import AIProviderError, LLMGateway, ModelRole
from app.services.topology import COREPAY_PROJECT_ID, DEMO_MEMBER_IDS, find_member, get_topology

router = APIRouter()
demo_router = APIRouter()


class AIStatus(BaseModel):
    status: Literal["ok", "unavailable"]
    models: dict[ModelRole, str]
    missing_models: list[str] = Field(default_factory=list)
    error: str | None = None


@router.get("/system/health", tags=["Sistema"])
async def health(database: Database, response: Response) -> dict[str, str]:
    try:
        await database.command("ping")
    except PyMongoError:
        response.status_code = 503
        return {"status": "unavailable", "mongodb": "unavailable"}
    return {"status": "ok", "mongodb": "ok"}


@router.get(
    "/system/ai-status",
    tags=["Sistema"],
    dependencies=[Depends(current_session)],
    responses={503: {"model": AIStatus}},
)
async def ai_status(request: Request, response: Response) -> AIStatus:
    gateway: LLMGateway = request.app.state.llm_gateway
    try:
        missing = await gateway.missing_models()
    except AIProviderError as error:
        response.status_code = 503
        return AIStatus(status="unavailable", models=gateway.models, error=str(error))

    if missing:
        response.status_code = 503
        return AIStatus(status="unavailable", models=gateway.models, missing_models=missing)
    return AIStatus(status="ok", models=gateway.models)


@demo_router.post("/auth/demo-session", tags=["Autenticación"])
async def demo_session(
    payload: DemoSessionRequest, database: Database, settings: AppSettings, response: Response
) -> DemoSessionResponse:
    if settings.demo_access_code:
        provided = payload.access_code.get_secret_value() if payload.access_code else ""
        if not compare_digest(provided.encode("utf-8"), settings.demo_access_code.encode("utf-8")):
            raise HTTPException(status_code=403, detail="Ingresa un código de acceso válido.")

    projects = [COREPAY_PROJECT_ID]
    member = await find_member(
        database, projects, DEMO_MEMBER_IDS[payload.role], payload.role, demo_only=True
    )
    if member is None:
        raise HTTPException(status_code=503, detail="La sesión de demostración no está disponible.")

    profile = MemberProfile(
        member_id=member.member_id,
        display_name=member.display_name,
        role=member.role,
        projects=projects,
    )
    response.headers["Cache-Control"] = "no-store"
    return DemoSessionResponse(
        access_token=issue_access_token(profile, settings),
        expires_in=SESSION_LIFETIME_SECONDS,
        profile=profile,
    )


@router.get("/auth/me", tags=["Autenticación"])
async def session_profile(session: AuthenticatedSession, database: Database) -> MemberProfile:
    projects = sorted(session.projects)
    member = await find_member(database, projects, session.sub, session.role)
    if member is None:
        raise HTTPException(status_code=403, detail="Sesión sin una membresía activa.")
    return MemberProfile(
        member_id=member.member_id,
        display_name=member.display_name,
        role=session.role,
        projects=projects,
    )


@router.get(
    "/projects/{project_id}/topology",
    tags=["Topología"],
    dependencies=[Depends(verify_project_access)],
)
async def project_topology(project_id: str, database: Database) -> ProjectTopology:
    topology = await get_topology(database, project_id)
    if topology is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    return topology


@router.get(
    "/internal/integration/health",
    tags=["Integración"],
    dependencies=[Depends(verify_integration_secret)],
)
async def integration_health() -> dict[str, str]:
    return {"status": "ok"}
