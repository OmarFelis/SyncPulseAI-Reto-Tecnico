from datetime import datetime, timezone
from uuid import uuid4

from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

from app.models.project_views import ACTIVE_IMPACT_STATES, CLOSED_IMPACT_STATES


def impact_module(impact: dict) -> str | None:
    side = impact.get("affected_side") or {}
    return impact.get("target_module_id") or side.get("affected_module_id") or side.get("module_id")


async def impact_predates_resolution(database: AsyncDatabase, impact: dict, session: AsyncClientSession) -> bool:
    cutoff = {"$gte": impact["occurred_at"]}
    resolved = await database.dependency_impacts.find_one({
        "project_id": impact["project_id"], "dedup_signature": impact["dedup_signature"],
        "resolution_state": {"$in": CLOSED_IMPACT_STATES},
        "$or": [{"resolved_at": cutoff}, {"latest_evidence_at": cutoff}, {"occurred_at": cutoff}],
    }, {"_id": 1}, session=session)
    return resolved is not None


async def persist_impact(database: AsyncDatabase, impact: dict, session: AsyncClientSession) -> None:
    impacts = database.dependency_impacts
    if await impact_predates_resolution(database, impact, session):
        return

    signature = {"project_id": impact["project_id"], "dedup_signature": impact["dedup_signature"]}
    active = await impacts.find_one(
        {**signature, "resolution_state": {"$in": ACTIVE_IMPACT_STATES}}, {"_id": 1}, session=session,
    )
    if active:
        update = {
            "$inc": {"occurrence_count": 1},
            "$push": {"evidence_timeline": impact["evidence_timeline"][0]},
            "$max": {"latest_evidence_at": impact["occurred_at"]},
        }
        if "agreement_ref_id" in impact:
            update["$set"] = {"agreement_ref_id": impact["agreement_ref_id"]}
        await impacts.update_one(
            {"_id": active["_id"], "evidence_timeline.event_id": {"$ne": impact["event_id"]}},
            update, session=session,
        )
        return

    saved = await impacts.update_one({"_id": impact["_id"]}, {"$setOnInsert": impact}, upsert=True, session=session)
    if saved.upserted_id is not None:
        await record_impact_notification(database, impact, session)


async def record_impact_notification(
    database: AsyncDatabase, impact: dict, session: AsyncClientSession | None = None, *, historical: bool = False
) -> bool:
    recipient = (impact.get("affected_side") or {}).get("owner_member_id")
    if not recipient:
        return False
    created_at = datetime.now(timezone.utc)
    notification = {
        "project_id": impact["project_id"], "recipient_member_id": recipient,
        "impact_id": str(impact["_id"]), "impact_category": impact["impact_category"],
        "severity": impact["severity"], "module_id": impact_module(impact), "is_read": historical,
        "created_at": (impact.get("created_at") or impact["occurred_at"]) if historical else created_at,
    }
    if historical:
        notification["read_at"] = created_at
    if impact["severity"] != "CRITICAL_BLOCKER":
        notification["external_delivery"] = {"status": "SKIPPED_LOW_SEVERITY"}
    elif not historical:
        notification["external_delivery"] = {"status": "PENDING"}
        if not impact.get("simulation_run_id"):
            notification["dispatch"] = {"token": uuid4().hex, "attempts": 0, "next_attempt_at": created_at}
    result = await database.notifications.update_one(
        {"_id": str(impact["_id"])}, {"$setOnInsert": notification}, upsert=True, session=session,
    )
    return result.upserted_id is not None
