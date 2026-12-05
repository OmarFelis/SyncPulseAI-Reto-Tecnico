import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter

from bson import ObjectId
from bson.codec_options import CodecOptions
from pydantic import ValidationError
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.models.ingest import AcceptedEvent, ConversationEvent, EventSource, EventState, EventTelemetry, GitHubEvent
from app.services.preprocessing import clip_patch, is_noise_file, resolve_members, resolve_modules
from app.services.topology import ProjectDirectory, get_topology

logger = logging.getLogger(__name__)


class ProjectNotFound(LookupError):
    """The ingestion request refers to an unknown project."""


@dataclass(frozen=True, slots=True)
class IngestResult:
    event: AcceptedEvent
    needs_processing: bool
    project_check_ms: float
    persist_ms: float


def prepare_event(event: ConversationEvent | GitHubEvent) -> dict:
    state = EventState.QUEUED
    metrics: dict[str, float] = {}
    envelope_fields = {"project_id", "idempotency_key"}
    if isinstance(event, GitHubEvent):
        source = EventSource.GITHUB
        started = perf_counter()
        relevant = []
        ignored = []
        for file in event.files:
            if is_noise_file(file):
                ignored.append(file.filename)
            else:
                relevant.append(file)
        metrics["noise_filter_ms"] = (perf_counter() - started) * 1000
        if not relevant:
            state = EventState.IGNORED_NOISE

        payload = event.model_dump(mode="json", exclude=envelope_fields | {"files"})
        payload["files"] = [
            {**file.model_dump(exclude={"patch"}), "patch": clip_patch(file.patch)}
            for file in relevant
        ]
        payload["ignored_filenames"] = ignored
    else:
        source = EventSource.CONVERSATION
        payload = event.model_dump(mode="json", exclude=envelope_fields)

    return {
        "_id": ObjectId(),
        "source": source.value,
        "state": state.value,
        "received_at": datetime.now(timezone.utc),
        "stage_metrics": metrics,
        "payload": payload,
    }


async def accept_event(
    database: AsyncDatabase, event: ConversationEvent | GitHubEvent, directory: ProjectDirectory
) -> IngestResult:
    started = perf_counter()
    if not await directory.contains(database, event.project_id):
        raise ProjectNotFound
    project_check_ms = (perf_counter() - started) * 1000

    key = {"project_id": event.project_id, "idempotency_key": event.idempotency_key}
    document = prepare_event(event)
    new_id = document["_id"]
    started = perf_counter()
    projection = {"state": 1, "extraction_lease_until": 1, "cross_lease_until": 1}
    try:
        stored = await database.raw_events.find_one_and_update(
            key, {"$setOnInsert": document}, upsert=True,
            return_document=ReturnDocument.AFTER, projection=projection,
        )
    except DuplicateKeyError:
        stored = await database.raw_events.find_one(key, projection)
        if stored is None:
            raise
    persist_ms = (perf_counter() - started) * 1000
    if stored is None:
        raise PyMongoError("El upsert no devolvió el evento persistido.")

    accepted = AcceptedEvent(event_id=str(stored["_id"]), state=stored["state"], deduplicated=stored["_id"] != new_id)
    now = datetime.now(timezone.utc)
    extraction_lease = stored.get("extraction_lease_until")
    cross_lease = stored.get("cross_lease_until")
    needs_processing = (
        accepted.state == EventState.QUEUED
        or (accepted.state == EventState.EXTRACTING and extraction_lease is not None and extraction_lease.replace(tzinfo=timezone.utc) <= now)
        or (accepted.state == EventState.CROSSING and (cross_lease is None or cross_lease.replace(tzinfo=timezone.utc) <= now))
    )
    return IngestResult(
        event=accepted,
        needs_processing=needs_processing,
        project_check_ms=project_check_ms,
        persist_ms=persist_ms,
    )


async def preprocess_event(database: AsyncDatabase, event_id: str) -> None:
    pending = {"_id": ObjectId(event_id), "state": EventState.QUEUED.value, "preprocessed_at": None}
    try:
        record = await database.raw_events.find_one(pending)
        if record is None:
            return
        try:
            topology = await get_topology(database, record["project_id"])
        except ValidationError:
            await mark_failed(database, pending, "INVALID_PROJECT_TOPOLOGY")
            return
        if topology is None:
            await mark_failed(database, pending, "PROJECT_NOT_FOUND")
            return

        started = perf_counter()
        payload = record["payload"]
        if record["source"] == EventSource.GITHUB:
            member_ids, unresolved = resolve_members(
                topology, [payload["author"]] if payload.get("author") else [], github=True
            )
            filenames = [
                name for file in payload["files"]
                for name in (file["filename"], file.get("previous_filename")) if name
            ]
            module_ids = resolve_modules(topology, payload["repo_full_name"], filenames)
        else:
            member_ids, unresolved = resolve_members(topology, payload.get("participants", []))
            module_ids = []

        await database.raw_events.update_one(
            pending,
            {"$set": {
                "preprocessed_at": datetime.now(timezone.utc),
                "stage_metrics.preprocess_ms": (perf_counter() - started) * 1000,
                "normalized": {"member_ids": member_ids, "unresolved_identities": unresolved, "module_ids": module_ids},
            }},
        )
    except PyMongoError:
        # An integration retry can resume a queued event that still lacks normalization.
        logger.warning("No se pudo preparar el evento %s en MongoDB.", event_id)


async def mark_failed(database: AsyncDatabase, pending: dict, code: str) -> None:
    await database.raw_events.update_one(pending, {"$set": {"state": EventState.FAILED.value, "error_code": code}})


async def get_event_telemetry(
    database: AsyncDatabase, event_id: str, projects: set[str]
) -> EventTelemetry | None:
    if not ObjectId.is_valid(event_id):
        return None
    collection = database.raw_events.with_options(codec_options=CodecOptions(tz_aware=True))
    projection = {
        "_id": 0, "project_id": 1, "source": 1, "state": 1, "received_at": 1,
        "simulation_run_id": 1, "simulation_scenario": 1,
        "preprocessed_at": 1, "extraction_started_at": 1, "extracted_at": 1, "crossed_at": 1,
        "stage_metrics": 1, "error_code": 1, "error_detail": 1,
    }
    record = await collection.find_one({"_id": ObjectId(event_id), "project_id": {"$in": sorted(projects)}}, projection)
    return EventTelemetry(event_id=event_id, **record) if record is not None else None
