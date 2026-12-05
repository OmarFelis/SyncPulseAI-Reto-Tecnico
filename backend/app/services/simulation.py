import logging
from collections import defaultdict
from datetime import datetime, timezone

from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.models.ingest import EventState
from app.models.simulation import AcceptedSimulation, SimulationRequest
from app.services.ai import EmbeddingClient, LLMGateway
from app.services.crossing import process_pipeline
from app.services.ingest import ProjectNotFound, prepare_event
from app.services.simulation_scenarios import scenario_events

logger = logging.getLogger(__name__)
FINISHED_STATES = {EventState.COMPLETED, EventState.IGNORED_NOISE, EventState.FAILED}


async def accept_simulation(
    database: AsyncDatabase, request: SimulationRequest, started_at: datetime,
) -> AcceptedSimulation:
    project = await database.projects_topology.find_one({"slug": request.project_id, "is_demo": True}, {"_id": 1})
    if project is None:
        raise ProjectNotFound

    run_id = str(ObjectId())
    documents = [
        {
            **prepare_event(event), "project_id": event.project_id, "idempotency_key": event.idempotency_key,
            "simulation_run_id": run_id, "simulation_scenario": request.scenario.value, "received_at": started_at,
        }
        for event in scenario_events(request.scenario, request.project_id, run_id, started_at)
    ]
    try:
        await database.raw_events.insert_many(documents)
    except PyMongoError:
        selection = {"project_id": request.project_id, "simulation_run_id": run_id}
        if await database.raw_events.count_documents(selection) != len(documents):
            await fail_queued(database, selection, "SIMULATION_ACCEPTANCE_ERROR")
            raise
    return AcceptedSimulation(
        run_id=run_id, scenario=request.scenario, event_ids=[str(document["_id"]) for document in documents],
    )


async def fail_queued(database: AsyncDatabase, selection: dict, code: str) -> None:
    await database.raw_events.update_many(
        {**selection, "state": EventState.QUEUED},
        {"$set": {"state": EventState.FAILED, "error_code": code}},
    )


async def clear_finished_simulations(database: AsyncDatabase, project_id: str, started_at: datetime) -> None:
    grouped = defaultdict(list)
    async for event in database.raw_events.find(
        {"project_id": project_id, "simulation_run_id": {"$type": "string"}, "received_at": {"$lt": started_at}},
        {"simulation_run_id": 1, "state": 1},
    ):
        grouped[event["simulation_run_id"]].append(event)

    async def delete_run(session: AsyncClientSession, run_id: str, event_ids: list[ObjectId]) -> None:
        related = {"project_id": project_id, "event_id": {"$in": event_ids}}
        impacts = await database.dependency_impacts.find(related, {"_id": 1}, session=session).to_list()
        impact_ids = [str(impact["_id"]) for impact in impacts]
        if impact_ids:
            await database.notifications.delete_many(
                {"project_id": project_id, "impact_id": {"$in": impact_ids}}, session=session,
            )
        await database.dependency_impacts.delete_many(related, session=session)
        await database.meeting_audits.delete_many(related, session=session)
        await database.knowledge_atoms.delete_many({**related, "simulation_run_id": run_id}, session=session)
        await database.raw_events.delete_many(
            {"project_id": project_id, "simulation_run_id": run_id, "_id": {"$in": event_ids}}, session=session,
        )

    for run_id, events in grouped.items():
        if all(event["state"] in FINISHED_STATES for event in events):
            async with database.client.start_session() as session:
                await session.with_transaction(lambda txn: delete_run(txn, run_id, [event["_id"] for event in events]))


async def process_simulation(
    database: AsyncDatabase, project_id: str, run: AcceptedSimulation, started_at: datetime,
    reset_before: bool, llm: LLMGateway, embeddings: EmbeddingClient,
) -> None:
    scope = {"project_id": project_id, "simulation_run_id": run.run_id}
    error_code = "SIMULATION_RESET_ERROR"
    try:
        if reset_before:
            await clear_finished_simulations(database, project_id, started_at)
        error_code = "SIMULATION_PROCESS_ERROR"
        for event_id in run.event_ids:
            await process_pipeline(database, event_id, llm, embeddings)
            stored = await database.raw_events.find_one({**scope, "_id": ObjectId(event_id)}, {"state": 1})
            if not stored or stored["state"] not in {EventState.COMPLETED, EventState.IGNORED_NOISE}:
                await fail_queued(database, scope, "SIMULATION_PREVIOUS_EVENT_FAILED")
                return
    except Exception as error:
        logger.warning("Falló la simulación %s (%s, %s).", run.run_id, error_code, type(error).__name__)
        try:
            await fail_queued(database, scope, error_code)
        except PyMongoError:
            logger.warning("No se pudo registrar el fallo de simulación %s.", run.run_id)
