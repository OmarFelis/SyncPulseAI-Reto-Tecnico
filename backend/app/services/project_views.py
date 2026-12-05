from asyncio import gather
from collections import Counter
from datetime import datetime, timezone

from bson import ObjectId
from bson.codec_options import CodecOptions
from fastapi.encoders import jsonable_encoder
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

from app.models.project_views import (
    ACTIVE_IMPACT_STATES, CLOSED_IMPACT_STATES, DependencyGraph, GraphEdge, GraphNode, ImpactDetail, ImpactState,
    ImpactSummary, MeetingDetail, MeetingSummary, NotificationItem,
)
from app.models.topology import ProjectTopology
from app.services.impacts import impact_module

UTC_CODEC = CodecOptions(tz_aware=True)
IMPACT_MODULE = {"$ifNull": ["$target_module_id", "$affected_side.affected_module_id", "$affected_side.module_id"]}
SUMMARY_IMPACT_FIELDS = {
    "project_id": 1, "impact_category": 1, "severity": 1, "confidence_score": 1, "resolution_state": 1,
    "target_module_id": 1, "occurrence_count": 1, "occurred_at": 1, "latest_evidence_at": 1,
    "affected_side.affected_module_id": 1, "affected_side.module_id": 1, "affected_side.owner_member_id": 1,
    "simulation_run_id": 1,
}
SUMMARY_MEETING_FIELDS = {
    "project_id": 1, "source": 1, "title": 1, "executive_summary": 1, "occurred_at": 1, "clarity_score": 1,
    "attendees": 1, "missing_stakeholders.member_id": 1,
}


class ImpactNotFound(LookupError):
    pass


class InvalidImpactTransition(ValueError):
    pass


def document_id(value: str) -> str | dict:
    return {"$in": [ObjectId(value), value]} if ObjectId.is_valid(value) else value


async def read_page(
    collection: AsyncCollection, query: dict, page: int, size: int, sort_field: str, projection: dict | None = None,
) -> tuple[list[dict], int]:
    cursor = collection.find(query, projection).sort([(sort_field, DESCENDING), ("_id", DESCENDING)])
    documents, total = await gather(cursor.skip((page - 1) * size).limit(size).to_list(), collection.count_documents(query))
    return documents, total


def impact_summary(document: dict) -> ImpactSummary:
    return ImpactSummary.model_validate({
        **document, "id": str(document["_id"]), "target_module_id": impact_module(document),
        "owner_member_id": (document.get("affected_side") or {}).get("owner_member_id"),
    })


def impact_detail(document: dict) -> ImpactDetail:
    return ImpactDetail(
        **impact_summary(document).model_dump(),
        event_id=str(document["event_id"]), agreement_ref_id=document.get("agreement_ref_id"),
        origin_side=jsonable_encoder(document["origin_side"], custom_encoder={ObjectId: str}),
        affected_side=jsonable_encoder(document["affected_side"], custom_encoder={ObjectId: str}),
        evidence_timeline=jsonable_encoder(document.get("evidence_timeline", []), custom_encoder={ObjectId: str}),
        actionable_recommendation=document["actionable_recommendation"],
        resolved_at=document.get("resolved_at"), resolved_by_member_id=document.get("resolved_by_member_id"),
    )


def meeting_summary(document: dict) -> MeetingSummary:
    return MeetingSummary.model_validate({
        **document, "id": str(document["_id"]), "attendee_count": len(document.get("attendees", [])),
        "missing_stakeholder_count": len(document.get("missing_stakeholders", [])),
    })


async def meeting_detail(database: AsyncDatabase, project_id: str, audit_id: str) -> MeetingDetail | None:
    audit = await database.meeting_audits.with_options(codec_options=UTC_CODEC).find_one({
        "project_id": project_id, "_id": document_id(audit_id),
    })
    if audit is None:
        return None
    children = await database.dependency_impacts.with_options(codec_options=UTC_CODEC).find({
        "project_id": project_id, "event_id": audit["event_id"],
    }, SUMMARY_IMPACT_FIELDS).sort([("occurred_at", DESCENDING), ("_id", DESCENDING)]).to_list()
    return MeetingDetail(
        **meeting_summary(audit).model_dump(), event_id=str(audit["event_id"]), attendees=audit.get("attendees", []),
        missing_stakeholders=audit.get("missing_stakeholders", []), governance_smells=audit.get("governance_smells", []),
        impacts=[impact_summary(document) for document in children],
    )


def build_graph(topology: ProjectTopology, counts: dict[str, Counter[str]]) -> DependencyGraph:
    nodes = []
    edges = []
    module_ids = {module.module_id for module in topology.modules}
    for module in topology.modules:
        active = counts.get(module.module_id, Counter())
        status, color = "ALIGNED", "green"
        if active["CRITICAL_BLOCKER"]:
            status, color = "CRITICAL_BLOCKER", "red"
        elif active["WARNING"]:
            status, color = "WARNING", "amber"
        nodes.append(GraphNode(
            id=module.module_id, owner_member_id=module.owner_member_id, status=status, color=color,
            active_impact_count=sum(active.values()),
        ))
        edges.extend(GraphEdge(source=module.module_id, target=target) for target in sorted(set(module.depends_on_module_ids) & module_ids))
    return DependencyGraph(nodes=nodes, edges=edges)


async def dependency_graph(database: AsyncDatabase, topology: ProjectTopology) -> DependencyGraph:
    counts: dict[str, Counter[str]] = {}
    async with await database.dependency_impacts.aggregate([
        {"$match": {"project_id": topology.slug, "resolution_state": {"$in": ACTIVE_IMPACT_STATES}}},
        {"$group": {"_id": {"module": IMPACT_MODULE, "severity": "$severity"}, "count": {"$sum": 1}}},
    ]) as cursor:
        async for row in cursor:
            key = row["_id"]
            if key.get("module"):
                counts.setdefault(key["module"], Counter())[key["severity"]] = row["count"]
    return build_graph(topology, counts)


def impact_transition(current: ImpactState, requested: ImpactState, member_id: str, now: datetime) -> dict:
    if current == requested:
        return {}
    if current in CLOSED_IMPACT_STATES:
        raise InvalidImpactTransition
    fields = {"resolution_state": requested, "updated_at": now}
    if requested in CLOSED_IMPACT_STATES:
        fields.update({"resolved_at": now, "resolved_by_member_id": member_id})
    return fields


async def change_impact_state(
    database: AsyncDatabase, project_id: str, impact_id: str, member_id: str, requested: ImpactState
) -> ImpactDetail:
    collection = database.dependency_impacts.with_options(codec_options=UTC_CODEC)
    selector = {"project_id": project_id, "_id": document_id(impact_id)}

    async def commit(session: AsyncClientSession) -> dict:
        impact = await collection.find_one(selector, session=session)
        if impact is None:
            raise ImpactNotFound
        now = datetime.now(timezone.utc)
        changes = impact_transition(impact["resolution_state"], requested, member_id, now)
        if not changes:
            return impact
        updated = await collection.find_one_and_update(
            {"project_id": project_id, "_id": impact["_id"], "resolution_state": impact["resolution_state"]},
            {"$set": changes}, return_document=ReturnDocument.AFTER, session=session,
        )
        if updated is None:
            raise InvalidImpactTransition
        if requested in CLOSED_IMPACT_STATES:
            await database.notifications.update_many(
                {"project_id": project_id, "impact_id": str(impact["_id"]), "is_read": False},
                {"$set": {"is_read": True, "read_at": now}}, session=session,
            )
        return updated

    async with database.client.start_session() as session:
        return impact_detail(await session.with_transaction(commit))


def notification_item(document: dict) -> NotificationItem:
    return NotificationItem.model_validate({**document, "id": str(document["_id"])})
