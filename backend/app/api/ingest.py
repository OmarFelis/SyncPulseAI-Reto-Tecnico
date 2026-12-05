from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pymongo.errors import DocumentTooLarge, PyMongoError

from app.core.database import Database
from app.core.security import AppSettings, AuthenticatedSession, verify_integration_secret
from app.models.ingest import AcceptedEvent, ConversationEvent, EventTelemetry, GitHubEvent
from app.models.simulation import AcceptedSimulation, SimulationRequest
from app.services.crossing import process_pipeline
from app.services.ingest import ProjectNotFound, accept_event, get_event_telemetry
from app.services.simulation import accept_simulation, process_simulation
from app.services.topology import ProjectDirectory

router = APIRouter(prefix="/ingest", tags=["Ingesta"])


def get_project_directory(request: Request) -> ProjectDirectory:
    return request.app.state.project_directory


KnownProjects = Annotated[ProjectDirectory, Depends(get_project_directory)]


async def submit_event(
    payload: ConversationEvent | GitHubEvent, database: Database, directory: ProjectDirectory,
    background: BackgroundTasks, request: Request, response: Response,
) -> AcceptedEvent:
    try:
        result = await accept_event(database, payload, directory)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.") from None
    except DocumentTooLarge:
        raise HTTPException(status_code=413, detail="El evento supera el tamaño admitido por MongoDB.") from None
    except PyMongoError:
        raise HTTPException(status_code=503, detail="No se pudo registrar el evento en MongoDB.") from None
    if result.needs_processing:
        background.add_task(
            process_pipeline, database, result.event.event_id,
            request.app.state.llm_gateway, request.app.state.embedding_client,
        )
    response.headers["Server-Timing"] = (
        f"project;dur={result.project_check_ms:.3f}, atlas_write;dur={result.persist_ms:.3f}"
    )
    return result.event


@router.post(
    "/conversations", status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(verify_integration_secret)],
)
async def ingest_conversation(
    payload: ConversationEvent, database: Database, directory: KnownProjects,
    background: BackgroundTasks, request: Request, response: Response,
) -> AcceptedEvent:
    return await submit_event(payload, database, directory, background, request, response)


@router.post(
    "/github", status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(verify_integration_secret)],
)
async def ingest_github(
    payload: GitHubEvent, database: Database, directory: KnownProjects,
    background: BackgroundTasks, request: Request, response: Response,
) -> AcceptedEvent:
    return await submit_event(payload, database, directory, background, request, response)


@router.get("/events/{event_id}")
async def event_telemetry(event_id: str, session: AuthenticatedSession, database: Database) -> EventTelemetry:
    try:
        telemetry = await get_event_telemetry(database, event_id, session.projects)
    except PyMongoError:
        raise HTTPException(status_code=503, detail="No se pudo leer la telemetría del evento.") from None
    if telemetry is None:
        raise HTTPException(status_code=404, detail="Evento no encontrado.")
    return telemetry


@router.post("/simulate", status_code=status.HTTP_202_ACCEPTED)
async def simulate(
    payload: SimulationRequest, session: AuthenticatedSession, database: Database,
    background: BackgroundTasks, request: Request, settings: AppSettings,
) -> AcceptedSimulation:
    if payload.project_id not in session.projects:
        raise HTTPException(status_code=403, detail="Acceso al proyecto denegado.")
    if payload.reset_before and settings.demo_access_code:
        raise HTTPException(status_code=403, detail="La demostración compartida conserva las corridas anteriores.")
    started_at = datetime.now(timezone.utc)
    try:
        accepted = await accept_simulation(database, payload, started_at)
    except ProjectNotFound:
        raise HTTPException(status_code=404, detail="Proyecto de demostración no encontrado.") from None
    except PyMongoError:
        raise HTTPException(status_code=503, detail="No se pudieron registrar los eventos de simulación.") from None
    background.add_task(
        process_simulation, database, payload.project_id, accepted, started_at, payload.reset_before,
        request.app.state.llm_gateway, request.app.state.embedding_client,
    )
    return accepted
