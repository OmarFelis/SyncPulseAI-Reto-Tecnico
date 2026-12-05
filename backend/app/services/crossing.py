import asyncio
import logging
from datetime import datetime, timedelta, timezone
from time import perf_counter

from bson import ObjectId
from pydantic import ValidationError
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.agents.forensic import judge_agreement_replacements, judge_candidates
from app.models.ingest import EventState
from app.services.ai import AIProviderError, EmbeddingClient, LLMGateway
from app.services.cross_candidates import retrieve_candidates
from app.services.cross_findings import CrossResults, accumulate_findings, split_agreement_candidates
from app.services.extraction import process_event
from app.services.impacts import persist_impact
from app.services.ingest import ProjectNotFound
from app.services.topology import get_topology

logger = logging.getLogger(__name__)
CROSS_LEASE_SECONDS = 900
CROSS_TIMEOUT_SECONDS = 600


async def process_pipeline(
    database: AsyncDatabase, event_id: str, llm: LLMGateway, embeddings: EmbeddingClient
) -> None:
    await process_event(database, event_id, llm, embeddings)
    await cross_event(database, event_id, llm)


async def cross_event(database: AsyncDatabase, event_id: str, llm: LLMGateway) -> None:
    now = datetime.now(timezone.utc)
    claim_id = ObjectId()
    try:
        event = await database.raw_events.find_one_and_update(
            {
                "_id": ObjectId(event_id), "state": EventState.CROSSING.value,
                "$or": [{"cross_lease_until": None}, {"cross_lease_until": {"$lte": now}}],
            },
            {"$set": {"cross_claim": claim_id, "cross_lease_until": now + timedelta(seconds=CROSS_LEASE_SECONDS)}},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError:
        logger.warning("No se pudo reservar el cruce del evento %s.", event_id)
        return
    if event is None:
        return

    claimed = {"_id": event["_id"], "state": EventState.CROSSING.value, "cross_claim": claim_id}
    started = perf_counter()
    detail = None
    try:
        async with asyncio.timeout(CROSS_TIMEOUT_SECONDS):
            project = await get_topology(database, event["project_id"])
            if project is None:
                raise ProjectNotFound
            topology = {module.module_id: module.depends_on_module_ids for module in project.modules}
            triggers = await database.knowledge_atoms.find({
                "project_id": event["project_id"], "event_id": event["_id"], "lifecycle_status": "ACTIVE",
            }, sort=[("_id", 1)]).to_list()
            results = CrossResults()
            for trigger in triggers:
                candidates = await retrieve_candidates(database, trigger, topology)
                agreements, other_candidates = split_agreement_candidates(trigger, candidates)
                if agreements:
                    results.replacement_candidate_pairs += len(agreements)
                    review = await judge_agreement_replacements(llm, trigger, agreements, event["payload"].get("text", ""))
                    accumulate_findings(results, trigger, agreements, review, topology, project)
                if other_candidates:
                    analysis = await judge_candidates(llm, trigger, other_candidates, topology)
                    accumulate_findings(results, trigger, other_candidates, analysis, topology, project)
        await publish_crossing(database, event["project_id"], claimed, results, (perf_counter() - started) * 1000)
    except ProjectNotFound:
        code = "PROJECT_NOT_FOUND"
    except ValidationError:
        code = "INVALID_PROJECT_TOPOLOGY"
    except AIProviderError as error:
        code = "CROSS_JUDGE_ERROR"
        detail = str(error)
    except TimeoutError:
        code = "CROSS_TIMEOUT"
    except PyMongoError:
        code = "CROSS_ATLAS_ERROR"
    else:
        return

    logger.warning("Cruce del evento %s falló con %s (%s).", event_id, code, detail or "sin detalle adicional")
    try:
        await database.raw_events.update_one(claimed, {
            "$set": {
                "state": EventState.FAILED.value, "error_code": code, "error_detail": detail,
                "stage_metrics.cross_ms": (perf_counter() - started) * 1000,
            },
            "$unset": {"cross_claim": "", "cross_lease_until": ""},
        })
    except PyMongoError:
        logger.warning("No se pudo registrar el fallo de cruce del evento %s.", event_id)


async def publish_crossing(
    database: AsyncDatabase, project_id: str, claimed: dict, results: CrossResults, elapsed_ms: float
) -> None:
    crossed_at = datetime.now(timezone.utc)

    async def commit(session: AsyncClientSession) -> None:
        transition = await database.raw_events.update_one(claimed, {
            "$set": {
                "state": EventState.COMPLETED.value, "crossed_at": crossed_at,
                "stage_metrics.cross_ms": elapsed_ms, "judge_verdict_counts": dict(results.verdict_counts),
                "cross_diagnostics": {
                    "candidate_pairs": results.candidate_pairs,
                    "replacement_candidate_pairs": results.replacement_candidate_pairs,
                    "agreement_event_ids": sorted(results.agreement_event_ids),
                    "returned_verdicts": dict(results.returned_verdicts),
                    "discarded": dict(results.discarded),
                    "impact_proposals": len(results.impacts),
                },
            },
            "$unset": {"cross_claim": "", "cross_lease_until": "", "error_code": "", "error_detail": ""},
        }, session=session)
        if not transition.matched_count:
            return

        involved = set(results.superseded) | set(results.superseded.values())
        for impact in results.impacts.values():
            involved.update([impact["origin_side"]["atom_id"], impact["affected_side"]["atom_id"]])
        if not involved:
            return
        atoms = database.knowledge_atoms
        active = {atom["_id"] async for atom in atoms.find({
            "_id": {"$in": sorted(involved)}, "project_id": project_id, "lifecycle_status": "ACTIVE",
        }, {"_id": 1}, session=session)}

        for previous, replacement in results.superseded.items():
            if previous in active and replacement in active:
                await atoms.update_one(
                    {"_id": previous, "project_id": project_id, "lifecycle_status": "ACTIVE"},
                    {"$set": {"lifecycle_status": "SUPERSEDED", "superseded_by_atom_id": replacement, "superseded_at": crossed_at}},
                    session=session,
                )
                active.discard(previous)

        for impact in results.impacts.values():
            if impact["origin_side"]["atom_id"] in active and impact["affected_side"]["atom_id"] in active:
                await persist_impact(database, impact, session)

    async with database.client.start_session() as session:
        try:
            await session.with_transaction(commit)
        except DuplicateKeyError:
            # A parallel event may have just created the collision. Reuse it on the next snapshot.
            await session.with_transaction(commit)
