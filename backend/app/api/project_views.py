from datetime import datetime, timezone
from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo import ReturnDocument

from app.core.database import Database
from app.core.security import verify_project_access
from app.models.auth import Role, SessionClaims
from app.models.project_views import (
    ACTIVE_IMPACT_STATES, DependencyGraph, ImpactDetail, ImpactState, ImpactStateChange, ImpactSummary,
    MarkNotificationsRead, MeetingDetail, MeetingSummary, NotificationPage, NotificationReadResult, Page, Severity,
)
from app.models.topology import ProjectTopology, TopologyUpdate
from app.services.project_views import (
    IMPACT_MODULE, SUMMARY_IMPACT_FIELDS, SUMMARY_MEETING_FIELDS, UTC_CODEC,
    ImpactNotFound, InvalidImpactTransition, change_impact_state, dependency_graph, document_id,
    impact_detail, impact_summary, meeting_detail, meeting_summary, notification_item, read_page,
)
from app.services.topology import get_topology

router = APIRouter(prefix="/projects/{project_id}")
ProjectSession = Annotated[SessionClaims, Depends(verify_project_access)]


def pagination(
    page: Annotated[int, Query(ge=1, le=20_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> tuple[int, int]:
    return page, page_size


Pagination = Annotated[tuple[int, int], Depends(pagination)]


@router.get("/meetings", tags=["Reuniones"], dependencies=[Depends(verify_project_access)])
async def list_meetings(project_id: str, database: Database, pagination: Pagination) -> Page[MeetingSummary]:
    page, size = pagination
    documents, total = await read_page(
        database.meeting_audits.with_options(codec_options=UTC_CODEC), {"project_id": project_id}, page, size,
        "occurred_at", SUMMARY_MEETING_FIELDS,
    )
    return Page[MeetingSummary](items=[meeting_summary(document) for document in documents], total=total, page=page, page_size=size)


@router.get("/meetings/{audit_id}", tags=["Reuniones"], dependencies=[Depends(verify_project_access)])
async def get_meeting(project_id: str, audit_id: str, database: Database) -> MeetingDetail:
    detail = await meeting_detail(database, project_id, audit_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Auditoría no encontrada.")
    return detail


@router.get("/dependencies", tags=["Dependencias"], dependencies=[Depends(verify_project_access)])
async def list_dependencies(
    project_id: str, database: Database, pagination: Pagination,
    state: ImpactState | None = None, severity: Severity | None = None,
    module_id: Annotated[str | None, Query(min_length=1)] = None,
) -> Page[ImpactSummary]:
    page, size = pagination
    query = {"project_id": project_id, "resolution_state": state or {"$in": ACTIVE_IMPACT_STATES}}
    if severity:
        query["severity"] = severity
    if module_id:
        query["$expr"] = {"$eq": [IMPACT_MODULE, {"$literal": module_id}]}
    documents, total = await read_page(
        database.dependency_impacts.with_options(codec_options=UTC_CODEC), query, page, size,
        "occurred_at", SUMMARY_IMPACT_FIELDS,
    )
    return Page[ImpactSummary](items=[impact_summary(document) for document in documents], total=total, page=page, page_size=size)


@router.get("/dependencies/graph", tags=["Dependencias"], dependencies=[Depends(verify_project_access)])
async def get_graph(project_id: str, database: Database) -> DependencyGraph:
    topology = await get_topology(database, project_id)
    if topology is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    return await dependency_graph(database, topology)


@router.get("/dependencies/{impact_id}", tags=["Dependencias"], dependencies=[Depends(verify_project_access)])
async def get_impact(project_id: str, impact_id: str, database: Database) -> ImpactDetail:
    impact = await database.dependency_impacts.with_options(codec_options=UTC_CODEC).find_one({
        "project_id": project_id, "_id": document_id(impact_id),
    })
    if impact is None:
        raise HTTPException(status_code=404, detail="Impacto no encontrado.")
    return impact_detail(impact)


@router.patch("/dependencies/{impact_id}/state", tags=["Dependencias"])
async def set_impact_state(
    project_id: str, impact_id: str, payload: ImpactStateChange, session: ProjectSession, database: Database,
) -> ImpactDetail:
    try:
        return await change_impact_state(database, project_id, impact_id, session.sub, payload.state)
    except ImpactNotFound:
        raise HTTPException(status_code=404, detail="Impacto no encontrado.") from None
    except InvalidImpactTransition:
        raise HTTPException(status_code=409, detail="La transición de estado no está permitida.") from None


def notification_scope(project_id: str, member_id: str) -> dict:
    return {"project_id": project_id, "recipient_member_id": member_id}


@router.get("/notifications", tags=["Alertas"])
async def list_notifications(
    project_id: str, session: ProjectSession, database: Database, pagination: Pagination, unread_only: bool = False,
) -> NotificationPage:
    page, size = pagination
    collection = database.notifications.with_options(codec_options=UTC_CODEC)
    scope = notification_scope(project_id, session.sub)
    unread_filter = {**scope, "is_read": False}
    documents, total = await read_page(collection, unread_filter if unread_only else scope, page, size, "created_at")
    unread = total if unread_only else await collection.count_documents(unread_filter)
    return NotificationPage(items=[notification_item(document) for document in documents], total=total, page=page, page_size=size, unread_count=unread)


@router.patch("/notifications/mark-read", tags=["Alertas"])
async def mark_notifications_read(
    project_id: str, payload: MarkNotificationsRead, session: ProjectSession, database: Database,
) -> NotificationReadResult:
    scope = {**notification_scope(project_id, session.sub), "is_read": False}
    identifiers = [*payload.notification_ids, *(ObjectId(value) for value in payload.notification_ids if ObjectId.is_valid(value))]
    selection = scope if payload.all else {**scope, "_id": {"$in": identifiers}}
    result = await database.notifications.update_many(
        selection, {"$set": {"is_read": True, "read_at": datetime.now(timezone.utc)}},
    )
    return NotificationReadResult(marked_read=result.modified_count, unread_count=await database.notifications.count_documents(scope))


@router.put("/topology", tags=["Topología"])
async def update_topology(project_id: str, payload: TopologyUpdate, session: ProjectSession, database: Database) -> ProjectTopology:
    if session.role != Role.TECH_LEAD:
        raise HTTPException(status_code=403, detail="Solo el Tech Lead puede editar la topología.")
    document = await database.projects_topology.find_one_and_update(
        {"slug": project_id}, {"$set": payload.model_dump(mode="json")}, return_document=ReturnDocument.AFTER,
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    return ProjectTopology.model_validate(document)
