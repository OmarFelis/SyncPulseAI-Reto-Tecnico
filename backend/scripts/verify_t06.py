"""Verify conversation extraction and GitHub analysis in the development cluster."""

import argparse
import asyncio
import sys
from math import isfinite
from time import perf_counter
from uuid import uuid4

import httpx
from bson import ObjectId
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client

API = "/api/v1"
TRANSCRIPT = (
    "Asistieron Elena y Carlos. Sofía, dueña de mobile-checkout, no asistió.\n"
    "Elena: Queda aprobado cambiar el contrato público de mobile-checkout: payment_status será obligatorio.\n"
    "Carlos: Confirmo la decisión de mobile-checkout. Hoy actualizo los ejemplos de ese contrato."
)
DIFF = (
    "@@ -1,2 +1,2 @@\n"
    " class PublicPaymentResponse:\n"
    "-    payment_status: str | None = None\n"
    "+    payment_status: str\n"
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def expect(response: httpx.Response, status: int) -> dict:
    require(response.status_code == status, f"{response.request.url.path}: HTTP {response.status_code}, esperado {status}.")
    return response.json()


async def wait_for_crossing(client: httpx.AsyncClient, event_id: str, headers: dict, timeout: int) -> None:
    deadline = perf_counter() + timeout
    while perf_counter() < deadline:
        data = expect(await client.get(f"{API}/ingest/events/{event_id}", headers=headers), 200)
        if data["state"] in {"CROSSING", "COMPLETED"}:
            require(bool(data.get("extracted_at")) and "extract_ms" in data["stage_metrics"], "Falta la métrica de extracción.")
            return
        require(data["state"] in {"QUEUED", "EXTRACTING"}, f"Evento {event_id}: {data['state']} ({data.get('error_code') or 'sin código'}).")
        await asyncio.sleep(0.5)
    raise RuntimeError(f"El evento {event_id} no llegó a CROSSING en {timeout} s.")


def valid_atom(atom: dict, module: str, source: str) -> bool:
    quote = atom["evidence"]["verbatim_snippet"]
    vector = atom["embedding"]
    return (
        atom["primary_module_id"] == module and bool(quote.strip()) and quote in source
        and len(vector) == 1024 and all(isinstance(value, float) and isfinite(value) for value in vector)
    )


async def verify(settings: Settings, timeout: int) -> None:
    require(settings.mongodb_db_name == "syncpulse_dev" and bool(settings.mongodb_uri), "Configura el Atlas de desarrollo.")
    require(bool(settings.integration_secret), "Configura N8N_INTEGRATION_SECRET en .env.")
    run_id = f"t06-check-{uuid4().hex}"
    integration = {"X-Integration-Secret": settings.integration_secret}

    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=15, trust_env=False) as client:
        expect(await client.get(f"{API}/system/health"), 200)
        demo = expect(await client.post(f"{API}/auth/demo-session", json={"role": "DEVELOPER"}), 200)
        jwt_headers = {"Authorization": f"Bearer {demo['access_token']}"}
        expect(await client.get(f"{API}/system/ai-status", headers=jwt_headers), 200)

        conversation_payload = {
            "project_id": "corepay", "idempotency_key": f"{run_id}-meeting", "external_ref": f"{run_id}-meeting",
            "source": "MEET", "title": "Validación T-06", "text": TRANSCRIPT, "participants": ["Elena", "Carlos"],
        }
        conversation_path = f"{API}/ingest/conversations"
        conversation = expect(await client.post(conversation_path, json=conversation_payload, headers=integration), 202)
        conversation_id = conversation["event_id"]
        print(f"Conversación aceptada: {conversation_id}")
        await wait_for_crossing(client, conversation_id, jwt_headers, timeout)

        replay = expect(await client.post(conversation_path, json=conversation_payload, headers=integration), 202)
        require(replay["deduplicated"] and replay["event_id"] == conversation_id, "El reenvío de la conversación debe conservar el ID.")

        github_payload = {
            "project_id": "corepay", "idempotency_key": f"{run_id}-github", "external_ref": f"{run_id}-github",
            "event_type": "PULL_REQUEST", "repo_full_name": "corepay/payments-api", "author": "corepay-carlos",
            "files": [{"filename": "src/payments.py", "patch": DIFF}],
        }
        github = expect(await client.post(f"{API}/ingest/github", json=github_payload, headers=integration), 202)
        github_id = github["event_id"]
        print(f"Cambio GitHub aceptado: {github_id}")
        await wait_for_crossing(client, github_id, jwt_headers, timeout)

    async with create_mongo_client(settings.mongodb_uri) as mongo:
        database = mongo[settings.mongodb_db_name]
        meeting_filter = {"project_id": "corepay", "event_id": ObjectId(conversation_id)}
        github_filter = {"project_id": "corepay", "event_id": ObjectId(github_id)}
        audit = await database.meeting_audits.find_one(meeting_filter)
        require(audit is not None, "No se encontró la auditoría en Atlas.")
        missing = audit["missing_stakeholders"]
        smells = audit["governance_smells"]
        require(audit["attendees"] == ["carlos", "elena"], "Los asistentes del registro no coinciden.")
        require(any(item["member_id"] == "sofia" and "mobile-checkout" in item["module_ids"] for item in missing),
                "La auditoría debe detectar la ausencia de Sofía en mobile-checkout.")
        require(audit["clarity_score"] == max(0, 100 - 15 * len(smells) - 20 * len(missing)), "El puntaje no coincide con la fórmula del plan.")
        require(await database.meeting_audits.count_documents(meeting_filter) == 1, "El reenvío duplicó la auditoría.")

        conversation_atoms = await database.knowledge_atoms.find({**meeting_filter, "origin_domain": "CONVERSATION"}).to_list()
        require(any(valid_atom(atom, "mobile-checkout", TRANSCRIPT) for atom in conversation_atoms),
                "Falta un átomo de la conversación con evidencia y vector de 1024 dimensiones.")
        impact_filter = {
            **meeting_filter, "impact_category": "GOVERNANCE_GAP", "resolution_state": "OPEN",
            "affected_side.module_id": "mobile-checkout", "affected_side.owner_member_id": "sofia",
        }
        impact = await database.dependency_impacts.find_one(impact_filter)
        require(impact is not None and impact["origin_side"]["verbatim_snippet"] in TRANSCRIPT,
                "Falta la alerta de gobernanza con evidencia literal.")
        require(await database.dependency_impacts.count_documents(impact_filter) == 1, "El reenvío duplicó la alerta.")

        code_atoms = await database.knowledge_atoms.find({**github_filter, "origin_domain": "CODE"}).to_list()
        require(any(valid_atom(atom, "payments-api", DIFF) for atom in code_atoms),
                "Falta un átomo de GitHub con evidencia del diff y vector de 1024 dimensiones.")

    print(f"OK Auditoría en Atlas: claridad {audit['clarity_score']}/100 y Sofía ausente en mobile-checkout")
    print("OK GOVERNANCE_GAP abierto y reenvío sin duplicados")
    print("OK Átomos conversacionales y de código con evidencia literal y vectores de 1024 dimensiones")
    print(f"Prefijo de los eventos de prueba: {run_id}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=120, help="Segundos máximos de espera por evento.")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout debe ser positivo.")
    try:
        asyncio.run(verify(Settings.from_environment(), args.timeout))
    except RuntimeError as error:
        print(f"T-06 pendiente: {error}", file=sys.stderr)
        return 1
    except (httpx.RequestError, PyMongoError, KeyError, TypeError, ValueError):
        print("T-06 pendiente: revisa la API local, Atlas y la forma de las respuestas.", file=sys.stderr)
        return 1
    print("T-06 validada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
