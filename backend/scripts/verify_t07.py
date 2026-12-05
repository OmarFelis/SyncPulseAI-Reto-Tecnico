"""Validate vector crossing, active-impact deduplication and agreement replacement in Atlas."""

import argparse
import asyncio
import json
import sys
from time import perf_counter
from uuid import uuid4

import httpx
from bson import ObjectId
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client
from scripts.verify_t06 import expect, require

API = "/api/v1"


async def wait_completed(client: httpx.AsyncClient, event_id: str, headers: dict, timeout: int) -> dict:
    deadline = perf_counter() + timeout
    delay = 1.0
    while perf_counter() < deadline:
        event = expect(await client.get(f"{API}/ingest/events/{event_id}", headers=headers), 200)
        if event["state"] == "COMPLETED":
            require(event.get("crossed_at") and "cross_ms" in event["stage_metrics"], "Falta la telemetría del cruce.")
            return event
        if event["state"] not in {"QUEUED", "EXTRACTING", "CROSSING"}:
            error = event.get("error_code") or "sin código"
            detail = f" {event['error_detail']}" if event.get("error_detail") else ""
            raise RuntimeError(f"Evento {event_id}: {event['state']} ({error}).{detail}")
        remaining = deadline - perf_counter()
        if remaining > 0:
            await asyncio.sleep(min(delay, remaining))
        delay = min(delay * 2, 4.0)
    raise RuntimeError(f"El evento {event_id} no llegó a COMPLETED en {timeout} s.")


async def show_diagnostics(database, event_id: str) -> None:
    require(ObjectId.is_valid(event_id), "El ID del evento debe ser un ObjectId válido.")
    identifier = ObjectId(event_id)
    state = await database.raw_events.find_one({"_id": identifier}, {
        "_id": 0, "state": 1, "error_code": 1, "error_detail": 1, "cross_diagnostics": 1, "judge_verdict_counts": 1,
    })
    require(state is not None, f"El evento {event_id} no existe en la base de desarrollo.")
    atoms = await database.knowledge_atoms.find({"event_id": identifier}, {
        "_id": 0, "origin_domain": 1, "atom_kind": 1, "primary_module_id": 1, "lifecycle_status": 1,
    }).to_list()
    impacts = await database.dependency_impacts.find({"evidence_timeline.event_id": identifier}, {
        "_id": 0, "impact_category": 1, "target_module_id": 1, "agreement_ref_id": 1,
        "evidence_timeline": {"$elemMatch": {"event_id": identifier}},
    }).to_list()
    for impact in impacts:
        entry = impact.pop("evidence_timeline")[0]
        for side in ("origin_side", "affected_side"):
            evidence = entry.get(side, {})
            impact[side] = {key: evidence[key] for key in ("ref_id", "origin_domain") if key in evidence}
    print(f"Diagnóstico {event_id}: {json.dumps({**state, 'atoms': atoms, 'impacts': impacts}, ensure_ascii=False)}")


async def inspect_event(settings: Settings, event_id: str) -> None:
    require(settings.mongodb_db_name == "syncpulse_dev" and bool(settings.mongodb_uri), "Configura el Atlas de desarrollo.")
    async with create_mongo_client(settings.mongodb_uri) as mongo:
        await show_diagnostics(mongo[settings.mongodb_db_name], event_id)


async def verify(settings: Settings, timeout: int) -> None:
    require(settings.mongodb_db_name == "syncpulse_dev" and bool(settings.mongodb_uri), "Configura el Atlas de desarrollo.")
    require(bool(settings.integration_secret), "Configura N8N_INTEGRATION_SECRET en .env.")
    suffix = uuid4().hex[:12]
    run = f"t07-check-{suffix}"
    field = f"audit_reference_{suffix}"
    original = f"En el contrato público de payments-api, la API debe devolver HTTP 422 si falta el campo {field}."
    transcript = f"Asistieron Carlos y Elena. Carlos, dueño de payments-api: Se aprueba esta regla. {original} Elena confirma el acuerdo."
    diff = (
        "@@ -12,3 +12,3 @@ def public_payment(request):\n"
        f"     if request.{field} is None:\n"
        "-        return Response(status_code=422)\n"
        "+        return Response(status_code=200)\n"
    )
    integration = {"X-Integration-Secret": settings.integration_secret}

    async with (
        httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=15, trust_env=False) as client,
        create_mongo_client(settings.mongodb_uri) as mongo,
    ):
        expect(await client.get(f"{API}/system/health"), 200)
        demo = expect(await client.post(f"{API}/auth/demo-session", json={"role": "TECH_LEAD"}), 200)
        jwt_headers = {"Authorization": f"Bearer {demo['access_token']}"}
        expect(await client.get(f"{API}/system/ai-status", headers=jwt_headers), 200)
        database = mongo[settings.mongodb_db_name]

        async def send(route: str, payload: dict, label: str) -> dict:
            accepted = expect(await client.post(f"{API}/ingest/{route}", json=payload, headers=integration), 202)
            print(f"{label}: {accepted['event_id']}")
            await wait_completed(client, accepted["event_id"], jwt_headers, timeout)
            return accepted

        meeting = {"project_id": "corepay", "source": "MEET", "participants": ["Elena", "Carlos"]}
        agreement = await send("conversations", {
            **meeting, "idempotency_key": f"{run}-agreement", "external_ref": f"{run}-agreement", "text": transcript,
        }, "Acuerdo inicial")
        agreement_atom = await database.knowledge_atoms.find_one({
            "event_id": ObjectId(agreement["event_id"]), "primary_module_id": "payments-api",
            "atom_kind": {"$in": ["DECISION", "CONSTRAINT"]}, "lifecycle_status": "ACTIVE",
        })
        if agreement_atom is None:
            await show_diagnostics(database, agreement["event_id"])
            raise RuntimeError("El extractor no guardó un acuerdo activo de payments-api.")
        change = {
            "project_id": "corepay", "event_type": "COMMIT", "repo_full_name": "corepay/payments-api",
            "author": "corepay-carlos", "branch": f"feature/{run}", "files": [{"filename": "src/payments.py", "patch": diff}],
        }
        first = await send("github", {
            **change, "idempotency_key": f"{run}-commit-1", "external_ref": f"{run}-commit-1",
        }, "Primer commit contradictorio")
        impact_query = {
            "project_id": "corepay", "impact_category": "SPEC_CODE_DRIFT", "target_module_id": "payments-api",
            "resolution_state": "OPEN", "agreement_ref_id": f"{run}-agreement",
        }
        initial = await database.dependency_impacts.find_one({
            **impact_query, "evidence_timeline.event_id": ObjectId(first["event_id"]),
        })
        if initial is None or initial["occurrence_count"] != 1:
            await show_diagnostics(database, first["event_id"])
            raise RuntimeError("El primer commit debe abrir un SPEC_CODE_DRIFT con una ocurrencia.")

        second_payload = {**change, "idempotency_key": f"{run}-commit-2", "external_ref": f"{run}-commit-2"}
        second = await send("github", second_payload, "Segundo commit contradictorio")
        replay = expect(await client.post(f"{API}/ingest/github", json=second_payload, headers=integration), 202)
        require(replay["deduplicated"] and replay["event_id"] == second["event_id"], "El reenvío del segundo commit debe conservar el ID.")
        impacts = await database.dependency_impacts.find(impact_query).to_list()
        if len(impacts) != 1 or impacts[0]["_id"] != initial["_id"] or impacts[0]["occurrence_count"] != 2:
            await show_diagnostics(database, second["event_id"])
            raise RuntimeError("Los dos commits deben dejar una sola alerta activa con occurrence_count=2.")
        impact = impacts[0]
        timeline = impact["evidence_timeline"]
        require(len(timeline) == 2 and {entry["event_id"] for entry in timeline} == {
            ObjectId(first["event_id"]), ObjectId(second["event_id"]),
        }, "La línea de evidencia debe contener los dos commits distintos.")
        require(impact["confidence_score"] >= 0.65 and impact["affected_side"]["owner_member_id"] == "carlos",
                "La alerta debe pasar el umbral y resolverse al dueño de payments-api.")
        for item in timeline:
            require(item["origin_side"]["verbatim_snippet"] in diff and item["affected_side"]["verbatim_snippet"] in transcript,
                    "El inspector debe conservar citas del diff y de la reunión.")
        print(f"OK Una sola alerta {impact['_id']} con occurrence_count=2 y dos citas verificables")

        replacement = await send("conversations", {
            **meeting, "idempotency_key": f"{run}-replacement", "external_ref": f"{run}-replacement",
            "text": (
                f"Carlos y Elena aprueban reemplazar explícitamente el acuerdo anterior de payments-api: {original} "
                f"Esa regla queda revocada. Desde ahora, {field} es opcional y si falta la API debe devolver HTTP 200."
            ),
        }, "Acuerdo que reemplaza la regla anterior")
        prior = await database.knowledge_atoms.find_one({
            "event_id": ObjectId(agreement["event_id"]), "primary_module_id": "payments-api", "lifecycle_status": "SUPERSEDED",
        })
        if prior is None:
            await show_diagnostics(database, replacement["event_id"])
            raise RuntimeError("El acuerdo anterior debe quedar SUPERSEDED.")
        current = await database.knowledge_atoms.find_one({
            "_id": prior["superseded_by_atom_id"], "event_id": ObjectId(replacement["event_id"]), "lifecycle_status": "ACTIVE",
        })
        require(current is not None, "El acuerdo anterior debe apuntar al átomo activo del nuevo evento.")
        print("OK Acuerdo anterior SUPERSEDED y reemplazo ACTIVE")

    print(f"Prefijo de los eventos de prueba: {run}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=120, help="Segundos máximos de espera por evento.")
    parser.add_argument("--inspect", metavar="EVENT_ID", help="Lee el diagnóstico de un evento previo en Atlas.")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout debe ser positivo.")
    try:
        settings = Settings.from_environment()
        if args.inspect:
            asyncio.run(inspect_event(settings, args.inspect))
            return 0
        asyncio.run(verify(settings, args.timeout))
    except RuntimeError as error:
        print(f"T-07 pendiente: {error}", file=sys.stderr)
        return 1
    except (httpx.RequestError, PyMongoError, KeyError, TypeError, ValueError):
        print("T-07 pendiente: revisa la API local, la respuesta de los proveedores y Atlas.", file=sys.stderr)
        return 1
    print("T-07 validada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
