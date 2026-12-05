"""Verify the T-08 HTTP endpoints and alert lifecycle in a separate Atlas development project."""

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client
from app.core.security import issue_access_token
from app.models.auth import MemberProfile
from app.services.extraction_results import governance_impact
from app.services.impacts import persist_impact
from scripts.seed_corepay import COREPAY
from scripts.verify_t06 import API, expect, require

QUOTE = "Se aprueba el cambio de contrato de mobile-checkout sin que participe Sofía."


def headers_for(member_id: str, project_id: str, settings: Settings) -> dict[str, str]:
    member = next(item for item in COREPAY.members if item.member_id == member_id)
    profile = MemberProfile(
        member_id=member.member_id, display_name=member.display_name, role=member.role, projects=[project_id],
    )
    return {"Authorization": f"Bearer {issue_access_token(profile, settings)}"}


def sample_event(project_id: str, timestamp: datetime) -> dict:
    return {
        "_id": ObjectId(), "project_id": project_id, "received_at": timestamp,
        "payload": {"source": "MEET", "external_ref": f"{project_id}-meeting"},
    }


async def save_impact(database: AsyncDatabase, impact: dict) -> None:
    async with database.client.start_session() as session:
        await session.with_transaction(lambda transaction: persist_impact(database, impact, transaction))


async def create_fixture(database: AsyncDatabase, project_id: str) -> tuple[ObjectId, dict, dict]:
    topology = COREPAY.model_dump(mode="json")
    await database.projects_topology.insert_one({**topology, "slug": project_id, "is_demo": True})
    event = sample_event(project_id, datetime.now(timezone.utc) - timedelta(seconds=5))
    audit_id = ObjectId()
    await database.meeting_audits.insert_one({
        "_id": audit_id, "event_id": event["_id"], "project_id": project_id,
        "source": "MEET", "title": "Validación T-08", "occurred_at": event["received_at"],
        "executive_summary": QUOTE, "attendees": ["elena"], "clarity_score": 60,
        "missing_stakeholders": [
            {"member_id": "sofia", "module_ids": ["mobile-checkout"]},
            {"member_id": "carlos", "module_ids": ["payments-api"]},
        ],
        "governance_smells": [],
    })
    mobile = governance_impact(event, "mobile-checkout", "sofia", "Sofía", QUOTE)
    payments = governance_impact(event, "payments-api", "carlos", "Carlos", "Carlos no participó.")
    await save_impact(database, mobile)
    await save_impact(database, payments)
    return audit_id, mobile, payments


def module_node(graph: dict, module: str) -> dict:
    return next((node for node in graph["nodes"] if node["id"] == module), {})


async def verify_reads(client, path, audit_id, mobile_id, lead) -> None:
    expect(await client.get(f"{path}/meetings"), 401)
    expect(await client.get(f"{API}/projects/corepay/meetings", headers=lead), 403)
    meetings = expect(await client.get(f"{path}/meetings", params={"page_size": 1}, headers=lead), 200)
    require(meetings["total"] == 1 and meetings["items"][0]["id"] == str(audit_id), "La lista debe incluir una auditoría.")
    audit = expect(await client.get(f"{path}/meetings/{audit_id}", headers=lead), 200)
    require(len(audit["impacts"]) == 2 and audit["missing_stakeholder_count"] == 2, "Faltan los impactos hijos de la auditoría.")

    filters = {"module_id": "mobile-checkout", "severity": "CRITICAL_BLOCKER"}
    dependencies = expect(await client.get(f"{path}/dependencies", params=filters, headers=lead), 200)
    require([item["id"] for item in dependencies["items"]] == [mobile_id], "El radar debe filtrar por módulo y severidad.")
    detail = expect(await client.get(f"{path}/dependencies/{mobile_id}", headers=lead), 200)
    require(detail["evidence_timeline"][0]["verbatim_snippet"] == QUOTE, "El expediente debe conservar la cita.")
    graph = expect(await client.get(f"{path}/dependencies/graph", headers=lead), 200)
    require(module_node(graph, "mobile-checkout").get("color") == "red", "El bloqueo abierto debe poner el nodo en rojo.")
    require({"source": "mobile-checkout", "target": "payments-api"} in graph["edges"], "Falta la arista de dependencia.")
    print("OK JWT, auditoría con impactos, filtros, evidencia y nodo rojo")


async def verify_notifications(client, path, mobile_id, payments_id, sofia, carlos) -> None:
    url = f"{path}/notifications"
    inbox = expect(await client.get(url, params={"unread_only": True}, headers=sofia), 200)
    require(
        inbox["unread_count"] == 1 and [item["impact_id"] for item in inbox["items"]] == [mobile_id],
        "Sofía solo debe recibir el impacto de su módulo.",
    )
    change = expect(await client.patch(f"{url}/mark-read", json={"notification_ids": [payments_id]}, headers=sofia), 200)
    require(change == {"marked_read": 0, "unread_count": 1}, "Sofía no debe modificar la bandeja de Carlos.")
    change = expect(await client.patch(f"{url}/mark-read", json={"all": True}, headers=carlos), 200)
    require(change == {"marked_read": 1, "unread_count": 0}, "Carlos debe poder marcar su bandeja como leída.")
    print("OK Bandejas y marcado de lectura aislados por destinatario")


async def resolve_impact(client, path, mobile_id, lead, sofia) -> dict:
    url = f"{path}/dependencies/{mobile_id}/state"
    acknowledged = expect(await client.patch(url, json={"state": "ACKNOWLEDGED"}, headers=lead), 200)
    require(acknowledged["resolution_state"] == "ACKNOWLEDGED", "El impacto debe poder reconocerse.")
    payload = {"state": "RESOLVED_ALIGNED"}
    closed = expect(await client.patch(url, json=payload, headers=lead), 200)
    repeated = expect(await client.patch(url, json=payload, headers=lead), 200)
    require(
        closed["resolution_state"] == "RESOLVED_ALIGNED" and closed["resolved_by_member_id"] == "elena"
        and closed["resolved_at"] and repeated["resolved_at"] == closed["resolved_at"],
        "El cierre debe quedar auditado y repetirse sin cambiar su fecha.",
    )
    expect(await client.patch(url, json={"state": "OPEN"}, headers=lead), 409)
    active = expect(await client.get(f"{path}/dependencies", headers=lead), 200)
    require(mobile_id not in {item["id"] for item in active["items"]}, "El impacto cerrado debe salir de la lista activa.")
    history = expect(await client.get(f"{path}/dependencies", params=payload, headers=lead), 200)
    require([item["id"] for item in history["items"]] == [mobile_id], "El impacto cerrado debe seguir en el histórico.")
    graph = expect(await client.get(f"{path}/dependencies/graph", headers=lead), 200)
    require(module_node(graph, "mobile-checkout").get("color") == "green", "El nodo sin bloqueos debe pasar a verde.")
    require(module_node(graph, "payments-api").get("color") == "red", "El otro nodo debe mantener su bloqueo.")
    inbox = expect(await client.get(f"{path}/notifications", params={"unread_only": True}, headers=sofia), 200)
    require(inbox["unread_count"] == 0, "El cierre debe sacar el impacto de las notificaciones sin leer.")
    print("OK Cierre auditado, bandeja activa actualizada y nodo verde")
    return closed


async def verify_index(database: AsyncDatabase, project_id: str, mobile: dict, closed: dict) -> None:
    selector = {"project_id": project_id, "dedup_signature": mobile["dedup_signature"]}
    stored = await database.dependency_impacts.find_one({"_id": mobile["_id"]})
    require(stored and stored["resolution_state"] == "RESOLVED_ALIGNED", "Atlas debe conservar el cierre.")

    cutoff = datetime.fromisoformat(closed["resolved_at"].replace("Z", "+00:00"))
    fresh = governance_impact(sample_event(project_id, cutoff + timedelta(seconds=1)), "mobile-checkout", "sofia", "Sofía", QUOTE)
    stale = governance_impact(sample_event(project_id, cutoff - timedelta(seconds=1)), "mobile-checkout", "sofia", "Sofía", QUOTE)
    await save_impact(database, stale)
    require(await database.dependency_impacts.count_documents(selector) == 1, "La evidencia antigua reabrió el impacto cerrado.")
    await save_impact(database, fresh)
    await save_impact(database, stale)
    active = await database.dependency_impacts.find_one({**selector, "resolution_state": "OPEN"})
    require(
        active and active["_id"] == fresh["_id"] and active["occurrence_count"] == 1
        and await database.dependency_impacts.count_documents(selector) == 2,
        "La evidencia posterior debe reutilizar la firma sin arrastrar evidencia vencida.",
    )
    try:
        await database.dependency_impacts.insert_one({**fresh, "_id": ObjectId()})
    except DuplicateKeyError:
        pass
    else:
        raise RuntimeError("El índice parcial debe impedir un segundo impacto activo de la misma firma.")
    print("OK Atlas reutiliza la firma tras el cierre, rechaza duplicados activos y descarta evidencia antigua")


async def verify_topology(client, path, project_id, sofia, lead) -> None:
    url = f"{path}/topology"
    topology = expect(await client.get(url, headers=sofia), 200)
    topology.pop("slug")
    topology["display_name"] = "CorePay en validación T-08"
    expect(await client.put(url, json=topology, headers=sofia), 403)
    updated = expect(await client.put(url, json=topology, headers=lead), 200)
    require(updated["slug"] == project_id, "La edición debe conservar el identificador del proyecto.")
    fetched = expect(await client.get(url, headers=lead), 200)
    require(fetched["display_name"] == topology["display_name"], "La topología editada debe quedar guardada.")
    print("OK Solo el Tech Lead edita la topología")


async def verify(settings: Settings) -> None:
    require(settings.mongodb_db_name == "syncpulse_dev" and bool(settings.mongodb_uri), "Configura el Atlas de desarrollo.")
    require(len(settings.jwt_secret_key.encode("utf-8")) >= 32, "Configura JWT_SECRET_KEY como en T-03.")
    project_id = f"t08-check-{uuid4().hex}"
    path = f"{API}/projects/{project_id}"
    lead, sofia, carlos = (headers_for(member, project_id, settings) for member in ("elena", "sofia", "carlos"))

    async with create_mongo_client(settings.mongodb_uri) as mongo, httpx.AsyncClient(
        base_url="http://127.0.0.1:8000", timeout=15, trust_env=False,
    ) as client:
        expect(await client.get(f"{API}/system/health"), 200)
        database = mongo[settings.mongodb_db_name]
        print(f"Proyecto de prueba en Atlas: {project_id}", flush=True)
        audit_id, mobile, payments = await create_fixture(database, project_id)
        await verify_reads(client, path, audit_id, mobile["_id"], lead)
        await verify_notifications(client, path, mobile["_id"], payments["_id"], sofia, carlos)
        closed = await resolve_impact(client, path, mobile["_id"], lead, sofia)
        await verify_index(database, project_id, mobile, closed)
        await verify_topology(client, path, project_id, sofia, lead)


def main() -> int:
    try:
        asyncio.run(verify(Settings.from_environment()))
    except RuntimeError as error:
        print(f"T-08 pendiente: {error}", file=sys.stderr)
        return 1
    except (httpx.RequestError, PyMongoError, KeyError, TypeError, ValueError) as error:
        print(f"T-08 pendiente ({type(error).__name__}): revisa Uvicorn, Atlas y la forma de las respuestas.", file=sys.stderr)
        return 1
    print("T-08 validada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
