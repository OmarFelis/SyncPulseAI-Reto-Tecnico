"""Verify authenticated delivery through n8n and Gmail in Atlas development."""

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

import httpx
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client
from app.services.delivery import EMAIL, delivery_enabled
from app.services.extraction_results import governance_impact
from scripts.seed_corepay import COREPAY
from scripts.verify_t06 import API, expect, require
from scripts.verify_t08 import save_impact

PROJECT_ID = "t10-check"


async def setup_recipient(database: AsyncDatabase, member_id: str, recipient: str) -> None:
    topology = database.projects_topology
    document = {**COREPAY.model_dump(mode="json"), "slug": PROJECT_ID, "t10_verification": True}
    await topology.update_one({"slug": PROJECT_ID}, {"$setOnInsert": document}, upsert=True)
    template = COREPAY.members[0].model_dump(mode="json")
    inserted = await topology.update_one({"slug": PROJECT_ID, "t10_verification": True}, {"$push": {
        "members": {**template, "member_id": member_id, "display_name": "Prueba T-10",
                    "emails": [recipient], "github_handle": member_id, "meeting_aliases": []},
    }})
    require(inserted.modified_count == 1, "El proyecto t10-check ya existe y no pertenece al verificador.")


def fixture_impact(run_id: str, member_id: str, severity: str) -> dict:
    event = {
        "_id": ObjectId(), "project_id": PROJECT_ID, "received_at": datetime.now(timezone.utc),
        "payload": {"source": "MEET", "external_ref": f"{run_id}-{severity}"},
    }
    impact = governance_impact(
        event, "payments-api", member_id, "Prueba T-10",
        f"Prueba de entrega {run_id} sobre el contrato de payments-api.",
    )
    return {**impact, "severity": severity}


async def wait_for_delivery(database: AsyncDatabase, impact_id: str, timeout: int) -> dict:
    deadline = perf_counter() + timeout
    notification = None
    while perf_counter() < deadline:
        notification = await database.notifications.find_one({"_id": impact_id, "project_id": PROJECT_ID})
        delivery = (notification or {}).get("external_delivery", {})
        if delivery.get("status") == "SENT":
            require(bool(delivery.get("provider_message_id")), "El callback debe guardar el identificador de Gmail.")
            return notification
        if delivery.get("status") == "FAILED":
            raise RuntimeError(f"Atlas registró FAILED ({delivery.get('error_code')}). Revisa la ejecución de Critical-Dispatch.")
        await asyncio.sleep(2)
    if notification and notification.get("dispatch", {}).get("claimed_at"):
        raise RuntimeError("n8n reservó la entrega, pero falta el callback. Revisa el nodo Gmail y la confirmación.")
    raise RuntimeError("Atlas aún espera la reserva de n8n. Revisa el trabajador, la URL de producción y la credencial Header Auth.")


async def check_source_event(database: AsyncDatabase, event_id: str, source: str) -> None:
    require(ObjectId.is_valid(event_id), f"ID inválido para {source}.")
    expected = "GITHUB" if source == "GITHUB" else "CONVERSATION"
    event = await database.raw_events.find_one({"_id": ObjectId(event_id), "source": expected})
    require(event is not None, f"Evento de {source} ausente en Atlas.")
    payload = event["payload"]
    if source == "GITHUB":
        require(any(item.get("patch") for item in payload["files"]), "El evento GitHub debe incluir un patch técnico.")
    else:
        source_matches = payload["source"] == "GMAIL" if source == "GMAIL" else payload["source"] in {"DRIVE", "MEET"}
        require(source_matches and bool(payload["text"].strip()), f"El evento debe contener una conversación de {source}.")
    print(f"OK {source}: {event_id} almacenado en Atlas ({event['state']})")


async def verify(settings: Settings, args: argparse.Namespace, recipient: str) -> None:
    require(settings.mongodb_db_name == "syncpulse_dev" and bool(settings.mongodb_uri), "Configura Atlas de desarrollo.")
    require(delivery_enabled(settings) and PROJECT_ID in settings.n8n_external_projects,
            "Configura N8N_OUTBOUND_WEBHOOK_URL y N8N_EXTERNAL_PROJECTS=t10-check en .env.")
    require(EMAIL.fullmatch(recipient) is not None, "Indica un correo válido que puedas revisar.")
    async with (
        create_mongo_client(settings.mongodb_uri) as mongo,
        httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=12, trust_env=False) as client,
    ):
        auth = {"X-Integration-Secret": settings.integration_secret}
        expect(await client.get(f"{API}/internal/integration/health"), 401)
        expect(await client.get(f"{API}/internal/integration/health", headers=auth), 200)
        dummy = {"token": uuid4().hex, "claim_id": "verify-t10", "status": "FAILED"}
        url = f"{API}/internal/notifications/{uuid4().hex}/delivery"
        expect(await client.patch(url, json=dummy), 401)
        expect(await client.patch(url, json=dummy, headers=auth), 404)
        database = mongo[settings.mongodb_db_name]
        for event_id, source in (
            (args.github_event_id, "GITHUB"), (args.drive_event_id, "DRIVE"), (args.gmail_event_id, "GMAIL"),
        ):
            if event_id:
                await check_source_event(database, event_id, source)

        run_id = f"t10-check-{uuid4().hex}"
        await setup_recipient(database, run_id, recipient)
        critical = fixture_impact(run_id, run_id, "CRITICAL_BLOCKER")
        warning = fixture_impact(run_id, run_id, "WARNING")
        await save_impact(database, warning)
        stored_warning = await database.notifications.find_one({"_id": warning["_id"]})
        require(stored_warning and stored_warning["external_delivery"]["status"] == "SKIPPED_LOW_SEVERITY"
                and "dispatch" not in stored_warning, "Una advertencia debe quedar en la bandeja interna.")
        await save_impact(database, critical)
        print(f"Notificación de prueba: {critical['_id']}", flush=True)
        sent = await wait_for_delivery(database, critical["_id"], args.timeout)
        await save_impact(database, critical)
        replay = await database.notifications.find_one({"_id": critical["_id"]})
        require(replay and replay["external_delivery"] == sent["external_delivery"], "El reenvío cambió la entrega registrada.")
        print("OK WARNING sin despacho y CRITICAL_BLOCKER confirmado por Gmail en Atlas")
        print(f"ID de mensaje Gmail: {sent['external_delivery']['provider_message_id']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipient", help="Buzón de prueba que recibirá un correo real.")
    parser.add_argument("--timeout", type=int, default=200)
    parser.add_argument("--github-event-id")
    parser.add_argument("--drive-event-id")
    parser.add_argument("--gmail-event-id")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout debe ser positivo.")
    try:
        recipient = args.recipient or input("Buzón de prueba para el correo real: ").strip()
        asyncio.run(verify(Settings.from_environment(), args, recipient))
    except RuntimeError as error:
        print(f"T-10 pendiente: {error}", file=sys.stderr)
        return 1
    except (httpx.RequestError, PyMongoError, OSError, EOFError, ValueError, TypeError, KeyError) as error:
        print(f"T-10 pendiente ({type(error).__name__}): revisa API local, Atlas y n8n.", file=sys.stderr)
        return 1
    print("Confirma la recepción del correo en el buzón de prueba.")
    if args.github_event_id and args.drive_event_id and args.gmail_event_id:
        print("T-10 validada.")
    else:
        print("T-10 despacho validado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
