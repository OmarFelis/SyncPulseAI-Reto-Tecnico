import asyncio
import logging
from collections import deque
from datetime import datetime, timedelta, timezone
from time import perf_counter

from bson import ObjectId
from pydantic import ValidationError
from pymongo import ReturnDocument, UpdateOne
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.agents.extractors import analyze_github, extract_conversation, locate_github_changes
from app.models.ingest import EventSource, EventState
from app.services.ai import AIProviderError, EmbeddingClient, InvalidProviderOutput, LLMGateway, ProviderRequestTooLarge
from app.services.extraction_results import (
    ExtractionRejected, ExtractionResult, conversation_result, github_extraction_from_locations, github_inputs, github_result,
)
from app.services.impacts import persist_impact
from app.services.ingest import preprocess_event
from app.services.topology import get_topology

logger = logging.getLogger(__name__)
LEASE_SECONDS = 900
EXTRACTION_TIMEOUT_SECONDS = 600


async def process_event(
    database: AsyncDatabase, event_id: str, llm: LLMGateway, embeddings: EmbeddingClient
) -> None:
    await preprocess_event(database, event_id)
    now = datetime.now(timezone.utc)
    claim_id = ObjectId()
    try:
        event = await database.raw_events.find_one_and_update(
            {
                "_id": ObjectId(event_id),
                "preprocessed_at": {"$type": "date"},
                "$or": [
                    {"state": EventState.QUEUED.value},
                    {"state": EventState.EXTRACTING.value, "extraction_lease_until": {"$lte": now}},
                ],
            },
            {"$set": {
                "state": EventState.EXTRACTING.value,
                "extraction_started_at": now,
                "extraction_claim": claim_id,
                "extraction_lease_until": now + timedelta(seconds=LEASE_SECONDS),
            }},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError:
        logger.warning("No se pudo reservar la extracción del evento %s.", event_id)
        return
    if event is None:
        return

    claimed = {"_id": event["_id"], "state": EventState.EXTRACTING.value, "extraction_claim": claim_id}
    started = perf_counter()
    detail = None
    try:
        async with asyncio.timeout(EXTRACTION_TIMEOUT_SECONDS):
            result = await extract_and_embed(database, event, llm, embeddings)
        await publish_results(database, claimed, result, (perf_counter() - started) * 1000)
    except ExtractionRejected as error:
        code = str(error)
        detail = error.detail
    except InvalidProviderOutput as error:
        code = "EXTRACTION_INVALID_OUTPUT"
        detail = str(error)
    except AIProviderError as error:
        code = "EXTRACTION_PROVIDER_ERROR"
        detail = str(error)
    except TimeoutError:
        code = "EXTRACTION_TIMEOUT"
    except ValidationError:
        code = "INVALID_PROJECT_TOPOLOGY"
    except PyMongoError:
        code = "EXTRACTION_PERSISTENCE_ERROR"
    else:
        return

    await record_failure(database, claimed, code, (perf_counter() - started) * 1000, detail)


async def extract_and_embed(
    database: AsyncDatabase, event: dict, llm: LLMGateway, embeddings: EmbeddingClient
) -> ExtractionResult:
    topology = await get_topology(database, event["project_id"])
    if topology is None:
        raise ExtractionRejected("PROJECT_NOT_FOUND")

    if event["source"] == EventSource.CONVERSATION:
        extraction = await extract_conversation(llm, event["payload"]["text"], [item.module_id for item in topology.modules])
        result = conversation_result(event, topology, extraction)
    else:
        files = github_inputs(event, topology)
        if not files:
            raise ExtractionRejected("GITHUB_NO_MAPPED_PATCH")
        result = await extract_github_result(event, files, llm)

    atoms_by_id = {atom["_id"]: atom for atom in result.atoms}
    result.atoms = list(atoms_by_id.values())
    vectors: dict[str, list[float]] = {}
    for atom in result.atoms:
        statement = atom["canonical_statement"]
        if statement not in vectors:
            vectors[statement] = await embeddings.embed(statement)
        atom["embedding"] = vectors[statement]
        atom["embedding_model"] = embeddings.model
    return result


def split_github_batch(files: list[dict]) -> tuple[list[dict], list[dict]] | None:
    if len(files) > 1:
        midpoint = len(files) // 2
        return files[:midpoint], files[midpoint:]

    file, = files
    text = file["patch"]
    lines = text.splitlines(keepends=True)
    if len(lines) > 1:
        midpoint = len(lines) // 2
        hunks = [index for index, line in enumerate(lines) if index > 0 and line.startswith("@@ ")]
        if hunks:
            midpoint = min(hunks, key=lambda index: abs(index - midpoint))
        first, second = "".join(lines[:midpoint]), "".join(lines[midpoint:])
    elif len(text) > 2048:
        midpoint = len(text) // 2
        first, second = text[:midpoint], text[midpoint:]
    else:
        return None
    return [{**file, "patch": first}], [{**file, "patch": second}]


async def extract_github_result(event: dict, files: list[dict], llm: LLMGateway) -> ExtractionResult:
    source_patches = {file["filename"]: file["patch"] for file in files}
    batches = deque([files])
    atoms = []
    while batches:
        batch = batches.popleft()
        try:
            result = await extract_github_batch(event, batch, llm, source_patches)
        except (ProviderRequestTooLarge, InvalidProviderOutput):
            divided = split_github_batch(batch)
            if divided is None:
                raise
            first, second = divided
            batches.appendleft(second)
            batches.appendleft(first)
        else:
            atoms.extend(result.atoms)
    if atoms:
        return ExtractionResult(atoms=atoms)
    return ExtractionResult(state=EventState.IGNORED_NOISE)


async def extract_github_batch(
    event: dict, files: list[dict], llm: LLMGateway, source_patches: dict[str, str],
) -> ExtractionResult:
    analysis = await analyze_github(llm, files)
    try:
        return github_result(event, files, analysis, source_patches=source_patches)
    except ExtractionRejected as first_error:
        indexed = {f"F{number}": file for number, file in enumerate(files, start=1)}
        locations = await locate_github_changes(llm, indexed)
        try:
            return github_result(
                event, files, github_extraction_from_locations(indexed, locations), source_patches=source_patches,
            )
        except ExtractionRejected as retry_error:
            details = " ".join(detail for detail in (first_error.detail, retry_error.detail) if detail)
            raise ExtractionRejected(str(retry_error), details) from None


async def publish_results(
    database: AsyncDatabase, claimed: dict, result: ExtractionResult, extract_ms: float
) -> None:
    async def commit(session: AsyncClientSession) -> None:
        transition = await database.raw_events.update_one(
            claimed,
            {
                "$set": {"state": result.state.value, "extracted_at": datetime.now(timezone.utc), "stage_metrics.extract_ms": extract_ms},
                "$unset": {"extraction_claim": "", "extraction_lease_until": "", "error_code": "", "error_detail": ""},
            },
            session=session,
        )
        if not transition.matched_count:
            return

        if result.audit is not None:
            await database.meeting_audits.update_one(
                {"_id": result.audit["_id"]}, {"$setOnInsert": result.audit}, upsert=True, session=session,
            )
        if result.atoms:
            await database.knowledge_atoms.bulk_write(
                [UpdateOne({"_id": atom["_id"]}, {"$setOnInsert": atom}, upsert=True) for atom in result.atoms],
                session=session,
            )
        for impact in result.impacts:
            await persist_impact(database, impact, session)

    async with database.client.start_session() as session:
        try:
            await session.with_transaction(commit)
        except DuplicateKeyError:
            # A concurrent event may already have published the same active impact.
            await session.with_transaction(commit)


async def record_failure(
    database: AsyncDatabase, claimed: dict, code: str, extract_ms: float, detail: str | None = None,
) -> None:
    logger.warning("Extracción del evento %s falló con %s.", claimed["_id"], code)
    try:
        await database.raw_events.update_one(
            claimed,
            {
                "$set": {
                    "state": EventState.FAILED.value, "error_code": code, "error_detail": detail,
                    "stage_metrics.extract_ms": extract_ms,
                },
                "$unset": {"extraction_claim": "", "extraction_lease_until": ""},
            },
        )
    except PyMongoError:
        logger.warning("No se pudo registrar el fallo del evento %s.", claimed["_id"])
