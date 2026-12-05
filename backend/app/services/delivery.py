import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import httpx
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.models.delivery import DeliveryCallback, DeliveryClaim, DeliveryResult
from app.models.project_views import ACTIVE_IMPACT_STATES
from app.services.project_views import UTC_CODEC, document_id
from app.services.topology import get_topology

logger = logging.getLogger(__name__)
MAX_HANDOFFS = 3
HANDOFF_DELAY = timedelta(seconds=25)
CLAIM_TIMEOUT = timedelta(minutes=10)
POLL_SECONDS = 5
EMAIL = re.compile(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+")


class DeliveryNotFound(LookupError):
    pass


class DeliveryConflict(RuntimeError):
    pass


def delivery_enabled(settings: Settings) -> bool:
    return bool(settings.n8n_outbound_webhook_url and settings.n8n_external_projects and settings.integration_secret)


async def claim_delivery(database: AsyncDatabase, notification_id: str, claim: DeliveryClaim) -> bool:
    collection = database.notifications
    selector = {"_id": notification_id, "dispatch.token": claim.token}
    claimed = await collection.update_one({
        **selector, "external_delivery.status": "PENDING", "dispatch.attempts": {"$gte": 1}, "dispatch.claimed_at": None,
    }, {"$set": {"dispatch.claimed_at": datetime.now(timezone.utc), "dispatch.claim_id": claim.claim_id}})
    if claimed.modified_count:
        return True
    existing = await collection.find_one(selector, {"dispatch.claim_id": 1, "external_delivery.status": 1})
    if existing is None:
        raise DeliveryNotFound
    return existing["external_delivery"]["status"] == "PENDING" and existing["dispatch"].get("claim_id") == claim.claim_id


async def confirm_delivery(database: AsyncDatabase, notification_id: str, callback: DeliveryCallback) -> DeliveryResult:
    collection = database.notifications.with_options(codec_options=UTC_CODEC)
    selector = {"_id": notification_id, "dispatch.token": callback.token, "dispatch.claim_id": callback.claim_id}
    match = {"external_delivery.status": "PENDING"}
    if callback.status == "SENT":
        match = {"$or": [
            match, {"external_delivery.status": "FAILED", "external_delivery.error_code": "CALLBACK_TIMEOUT"},
        ]}
    delivery = {"status": callback.status, "finished_at": datetime.now(timezone.utc)}
    if callback.status == "SENT":
        delivery["provider_message_id"] = callback.provider_message_id
    else:
        delivery["error_code"] = "PROVIDER_SEND_FAILED"
    result = await collection.find_one_and_update(
        {**selector, **match, "dispatch.claimed_at": {"$type": "date"}},
        {"$set": {"external_delivery": delivery}}, projection={"external_delivery": 1},
        return_document=ReturnDocument.AFTER,
    )
    if result is not None:
        return DeliveryResult.model_validate(result["external_delivery"])
    existing = await collection.find_one(selector, {"external_delivery": 1})
    if existing is None:
        raise DeliveryNotFound
    old = existing["external_delivery"]
    if old["status"] == callback.status and old.get("provider_message_id") == callback.provider_message_id:
        return DeliveryResult.model_validate(old)
    raise DeliveryConflict


async def expire_deliveries(database: AsyncDatabase, scope: dict, now: datetime) -> None:
    collection = database.notifications
    for condition, code in (
        ({"dispatch.claimed_at": {"$lte": now - CLAIM_TIMEOUT}}, "CALLBACK_TIMEOUT"),
        ({"dispatch.claimed_at": None, "dispatch.attempts": {"$gte": MAX_HANDOFFS},
          "dispatch.next_attempt_at": {"$lte": now}}, "N8N_HANDOFF_FAILED"),
    ):
        await collection.update_many({**scope, **condition}, {"$set": {
            "external_delivery": {"status": "FAILED", "error_code": code, "finished_at": now},
        }})


def delivery_message(notification: dict, impact: dict, recipient: str, app_url: str, web_url: str = "") -> dict:
    project_id, impact_id = notification["project_id"], notification["impact_id"]
    if web_url:
        query = urlencode({"project": project_id, "impact": impact_id})
        link = f"{web_url}/?{query}"
    elif app_url:
        link = f"{app_url}/projects/{quote(project_id, safe='')}/dependencies/{quote(impact_id, safe='')}"
    else:
        link = ""
    evidence = [side.get("verbatim_snippet") for side in (impact["origin_side"], impact["affected_side"])]
    message = [
        f"Proyecto: {project_id}",
        f"Módulo: {notification['module_id']}",
        f"Categoría: {notification['impact_category']}",
        impact["actionable_recommendation"],
        *(snippet for snippet in evidence if snippet),
    ]
    if link:
        message.append(f"Abrir impacto: {link}")
    return {
        "notification_id": str(notification["_id"]), "token": notification["dispatch"]["token"],
        "to": recipient, "subject": f"SyncPulse AI | Bloqueo crítico · {impact_id[:12]}",
        "message": "\n\n".join(message),
    }


async def handoff_delivery(
    database: AsyncDatabase, client: httpx.AsyncClient, settings: Settings, notification: dict,
) -> None:
    project_id = notification["project_id"]
    impact = await database.dependency_impacts.find_one({
        "project_id": project_id, "_id": document_id(notification["impact_id"]),
        "resolution_state": {"$in": ACTIVE_IMPACT_STATES},
    })
    topology = await get_topology(database, project_id)
    addresses = next(
        (member.emails for member in topology.members if member.member_id == notification["recipient_member_id"]), [],
    ) if topology and topology.plan_tier == "ENTERPRISE" else []
    recipient = next((address for address in addresses if EMAIL.fullmatch(address)), None)
    if impact is None or recipient is None:
        code = "IMPACT_INACTIVE" if impact is None else "RECIPIENT_NOT_AVAILABLE"
        await database.notifications.update_one({
            "_id": notification["_id"], "external_delivery.status": "PENDING", "dispatch.claimed_at": None,
        }, {"$set": {"external_delivery": {
            "status": "FAILED", "error_code": code, "finished_at": datetime.now(timezone.utc),
        }}})
        return
    response = await client.post(
        settings.n8n_outbound_webhook_url,
        json=delivery_message(
            notification, impact, recipient, settings.syncpulse_app_url, settings.syncpulse_web_url,
        ),
        headers={"X-Integration-Secret": settings.integration_secret},
    )
    if not response.is_success:
        logger.warning("n8n respondió HTTP %s al recibir el aviso %s.", response.status_code, notification["_id"])


async def dispatch_pending(database: AsyncDatabase, client: httpx.AsyncClient, settings: Settings) -> None:
    scope = {"project_id": {"$in": list(settings.n8n_external_projects)}, "external_delivery.status": "PENDING"}
    now = datetime.now(timezone.utc)
    await expire_deliveries(database, scope, now)
    for _ in range(10):
        now = datetime.now(timezone.utc)
        item = await database.notifications.find_one_and_update({
            **scope, "dispatch.token": {"$type": "string"}, "dispatch.claimed_at": None,
            "dispatch.attempts": {"$lt": MAX_HANDOFFS}, "dispatch.next_attempt_at": {"$lte": now},
        }, {
            "$inc": {"dispatch.attempts": 1}, "$set": {"dispatch.next_attempt_at": now + HANDOFF_DELAY},
        }, sort=[("dispatch.next_attempt_at", 1)], return_document=ReturnDocument.AFTER)
        if item is None:
            return
        try:
            await handoff_delivery(database, client, settings, item)
        except httpx.HTTPError as error:
            logger.warning("No se pudo entregar el aviso %s a n8n (%s).", item["_id"], type(error).__name__)


async def run_delivery_worker(database: AsyncDatabase, settings: Settings) -> None:
    async with httpx.AsyncClient(timeout=10, trust_env=False, follow_redirects=False) as client:
        while True:
            try:
                await dispatch_pending(database, client, settings)
            except (PyMongoError, ValueError) as error:
                logger.warning("Despacho n8n temporalmente indisponible (%s).", type(error).__name__)
            await asyncio.sleep(POLL_SECONDS)
