"""Validate the three simulation scenarios against the running API and Atlas development."""

import argparse
import asyncio
import sys
from collections import Counter
from datetime import datetime, timezone
from math import isfinite
from time import perf_counter
from uuid import uuid4

import httpx
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client
from app.models.simulation import Scenario
from scripts.seed_corepay import COREPAY
from scripts.verify_t06 import API, expect, require
from scripts.verify_t07 import show_diagnostics, wait_completed
from scripts.verify_t08 import headers_for

EXPECTED_IMPACTS = {
    Scenario.DRIFT_AND_BLINDSPOT: Counter({"GOVERNANCE_GAP": 1, "SPEC_CODE_DRIFT": 1}),
    Scenario.DUPLICATE_SILENT_WIP: Counter({"DUPLICATE_WORK": 1}),
    Scenario.DEDUP_AND_EVOLUTION: Counter({"SPEC_CODE_DRIFT": 1}),
}
EVENT_COUNTS = {
    Scenario.DRIFT_AND_BLINDSPOT: 2,
    Scenario.DUPLICATE_SILENT_WIP: 2,
    Scenario.DEDUP_AND_EVOLUTION: 4,
}


async def verify_telemetry(
    client: httpx.AsyncClient, event_id: str, headers: dict, timeout: int, run_id: str, scenario: Scenario,
) -> None:
    event = await wait_completed(client, event_id, headers, timeout)
    require(event["simulation_run_id"] == run_id and event["simulation_scenario"] == scenario, "La telemetría debe identificar la corrida.")
    timestamps = [
        datetime.fromisoformat(event[key])
        for key in ("received_at", "preprocessed_at", "extraction_started_at", "extracted_at", "crossed_at")
    ]
    require(timestamps == sorted(timestamps), "Las etapas de telemetría quedaron fuera de orden.")
    metrics = ["preprocess_ms", "extract_ms", "cross_ms"]
    if event["source"] == "GITHUB":
        metrics.append("noise_filter_ms")
    require(
        all(key in event["stage_metrics"] and isfinite(event["stage_metrics"][key]) and event["stage_metrics"][key] >= 0
            for key in metrics),
        "Falta al menos una métrica de procesamiento.",
    )
    print(f"  {event_id} COMPLETED · " + ", ".join(f"{key}={event['stage_metrics'][key]:.1f}" for key in metrics), flush=True)


async def verify_results(database: AsyncDatabase, project_id: str, scenario: Scenario, event_ids: list[ObjectId]) -> list[str]:
    query = {"project_id": project_id, "event_id": {"$in": event_ids}}
    impacts = await database.dependency_impacts.find(query).to_list()
    expected = EXPECTED_IMPACTS[scenario]
    require(Counter(impact["impact_category"] for impact in impacts) == expected, f"{scenario} debe producir {dict(expected)}.")
    require(
        all(impact["resolution_state"] == "OPEN" and impact["confidence_score"] >= 0.65 and impact["evidence_timeline"]
            for impact in impacts),
        "Faltan alertas abiertas con certeza y evidencia.",
    )
    sources = {}
    async for document in database.raw_events.find({"project_id": project_id, "_id": {"$in": event_ids}}, {"payload": 1}):
        payload = document["payload"]
        sources[payload["external_ref"]] = [payload["text"]] if "text" in payload else [
            file["patch"] for file in payload["files"] if file["patch"]
        ]
    for impact in impacts:
        for entry in impact["evidence_timeline"]:
            sides = (entry["origin_side"], entry["affected_side"]) if "origin_side" in entry else (entry,)
            for side in sides:
                quote = side["verbatim_snippet"]
                require(bool(quote.strip()) and any(quote in text for text in sources.get(side["ref_id"], [])),
                        "Una cita del impacto no coincide con su evento de origen.")

    if scenario == Scenario.DRIFT_AND_BLINDSPOT:
        audit = await database.meeting_audits.find_one({"project_id": project_id, "event_id": event_ids[0]})
        require(audit and any(
            member["member_id"] == "carlos" and "payments-api" in member["module_ids"]
            for member in audit["missing_stakeholders"]
        ), "La reunión debe registrar la ausencia de Carlos en payments-api.")
    elif scenario == Scenario.DUPLICATE_SILENT_WIP:
        impact, = impacts
        require(
            {impact["origin_side"]["module_id"], impact["affected_side"]["module_id"]} == {"payments-api", "auth-service"}
            and impact["affected_side"]["owner_member_id"] == "diego",
            "El trabajo duplicado debe vincular payments-api y auth-service.",
        )
    else:
        impact, = impacts
        require(
            impact["occurrence_count"] == 2 and len(impact["evidence_timeline"]) == 2
            and {entry["event_id"] for entry in impact["evidence_timeline"]} == set(event_ids[1:3]),
            "Los dos commits deben actualizar la misma alerta con sus evidencias.",
        )
        previous = await database.knowledge_atoms.find_one({
            "project_id": project_id, "event_id": event_ids[0], "lifecycle_status": "SUPERSEDED",
        })
        require(previous is not None, "La regla anterior debe quedar SUPERSEDED.")
        current = await database.knowledge_atoms.find_one({
            "project_id": project_id, "_id": previous["superseded_by_atom_id"],
            "event_id": event_ids[-1], "lifecycle_status": "ACTIVE",
        })
        require(current is not None, "El acuerdo anterior debe apuntar al reemplazo ACTIVE.")
        replacement = await database.raw_events.find_one({"project_id": project_id, "_id": event_ids[-1]})
        require(replacement["judge_verdict_counts"].get("SUPERSEDES_PREVIOUS_AGREEMENT", 0) >= 1,
                "Debe registrarse el veredicto de reemplazo.")
    return [str(impact["_id"]) for impact in impacts]


async def run_scenario(
    client: httpx.AsyncClient, database: AsyncDatabase, project_id: str, headers: dict, scenario: Scenario,
    timeout: int, *, reset: bool = False,
) -> tuple[list[ObjectId], list[str], float]:
    started = perf_counter()
    response = await client.post(f"{API}/ingest/simulate", json={
        "scenario": scenario, "project_id": project_id, "reset_before": reset,
    }, headers=headers)
    elapsed_ms = (perf_counter() - started) * 1000
    accepted = expect(response, 202)
    raw_ids = accepted["event_ids"]
    require(
        accepted["scenario"] == scenario and len(set(raw_ids)) == len(raw_ids) == EVENT_COUNTS[scenario],
        f"{scenario} debe devolver todos los IDs en orden de ejecución.",
    )
    print(f"{scenario} · {accepted['run_id']} · HTTP 202 en {elapsed_ms:.1f} ms", flush=True)
    event_ids = [ObjectId(value) for value in raw_ids]
    try:
        for event_id in raw_ids:
            await verify_telemetry(client, event_id, headers, timeout, accepted["run_id"], scenario)
        impacts = await verify_results(database, project_id, scenario, event_ids)
        if scenario == Scenario.DRIFT_AND_BLINDSPOT:
            graph = expect(await client.get(f"{API}/projects/{project_id}/dependencies/graph", headers=headers), 200)
            require(any(node["id"] == "payments-api" and node["color"] == "red" for node in graph["nodes"]),
                    "El escenario de desvío debe poner payments-api en rojo.")
    except RuntimeError:
        for event_id in raw_ids:
            await show_diagnostics(database, event_id)
        raise
    print(f"OK {scenario} · veredictos y evidencias confirmados en Atlas", flush=True)
    return event_ids, impacts, elapsed_ms


async def verify(settings: Settings, timeout: int) -> None:
    require(settings.mongodb_db_name == "syncpulse_dev" and bool(settings.mongodb_uri), "Configura el Atlas de desarrollo.")
    require(len(settings.jwt_secret_key.encode("utf-8")) >= 32, "Configura JWT_SECRET_KEY como en T-03.")
    project_id = f"t09-check-{uuid4().hex}"
    headers = headers_for("elena", project_id, settings)
    async with (
        create_mongo_client(settings.mongodb_uri) as mongo,
        httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=15, trust_env=False) as client,
    ):
        expect(await client.get(f"{API}/system/health"), 200)
        database = mongo[settings.mongodb_db_name]
        topology = {**COREPAY.model_dump(mode="json"), "slug": project_id, "is_demo": True}
        await database.projects_topology.insert_one(topology.copy())
        sentinel = ObjectId()
        await database.raw_events.insert_one({
            "_id": sentinel, "project_id": project_id, "idempotency_key": "t09-non-simulated-event",
            "received_at": datetime.now(timezone.utc), "state": "COMPLETED",
        })
        await database.knowledge_atoms.insert_one({"_id": str(sentinel), "event_id": sentinel, "project_id": project_id})
        print(f"Proyecto de prueba en Atlas: {project_id}", flush=True)

        url = f"{API}/ingest/simulate"
        payload = {"scenario": Scenario.DRIFT_AND_BLINDSPOT}
        expect(await client.post(url, json=payload), 401)
        expect(await client.post(url, json=payload, headers=headers), 403)

        previous_events, previous_impacts, timings = [], [], []
        for scenario in Scenario:
            reset = scenario == Scenario.DEDUP_AND_EVOLUTION
            events, impacts, elapsed = await run_scenario(client, database, project_id, headers, scenario, timeout, reset=reset)
            timings.append(elapsed)
            if not reset:
                previous_events.extend(events)
                previous_impacts.extend(impacts)

        related = {"project_id": project_id, "event_id": {"$in": previous_events}}
        for collection in (database.knowledge_atoms, database.meeting_audits, database.dependency_impacts):
            require(await collection.count_documents(related) == 0, f"reset_before debe limpiar {collection.name} de corridas anteriores.")
        require(await database.raw_events.count_documents({
            "project_id": project_id, "_id": {"$in": previous_events},
        }) == 0, "reset_before debe limpiar la telemetría anterior.")
        require(await database.notifications.count_documents({
            "project_id": project_id, "impact_id": {"$in": previous_impacts},
        }) == 0, "reset_before debe limpiar las notificaciones de corridas anteriores.")
        require(await database.raw_events.find_one({"_id": sentinel}), "reset_before debe conservar el evento normal.")
        require(await database.knowledge_atoms.find_one({"_id": str(sentinel)}), "reset_before debe conservar el átomo normal.")
        updated = await database.projects_topology.find_one({"slug": project_id}, {"_id": 0})
        require(updated == topology, "reset_before debe conservar la topología original.")
        print("OK reset_before conserva la topología y los datos ajenos al simulador")
        require(max(timings) < 300, f"La aceptación HTTP alcanzó {max(timings):.1f} ms y el objetivo es menos de 300 ms.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=240, help="Segundos máximos de espera por evento.")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout debe ser positivo.")
    try:
        asyncio.run(verify(Settings.from_environment(), args.timeout))
    except RuntimeError as error:
        print(f"T-09 pendiente: {error}", file=sys.stderr)
        return 1
    except (httpx.RequestError, PyMongoError, KeyError, TypeError, ValueError) as error:
        print(f"T-09 pendiente ({type(error).__name__}): revisa Uvicorn, Atlas y la forma de las respuestas.", file=sys.stderr)
        return 1
    print("T-09 validada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
