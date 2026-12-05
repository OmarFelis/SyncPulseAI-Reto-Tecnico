"""Validate T‑05 via the local API and the CorePay development database."""

import asyncio
import sys
from time import perf_counter
from uuid import uuid4

import httpx
from bson import ObjectId
from pymongo.errors import PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client

INGEST = "/api/v1/ingest"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def expect(response: httpx.Response, status: int) -> None:
    require(
        response.status_code == status,
        f"{response.request.method} {response.request.url.path} devolvió HTTP {response.status_code}, se esperaba {status}.",
    )


async def telemetry(client: httpx.AsyncClient, event_id: str, headers: dict[str, str]) -> dict:
    response = await client.get(f"{INGEST}/events/{event_id}", headers=headers)
    expect(response, 200)
    data = response.json()
    require("payload" not in data and "normalized" not in data, "La telemetría expone datos privados del evento.")
    return data


async def wait_preprocessed(client: httpx.AsyncClient, event_id: str, headers: dict[str, str]) -> dict:
    deadline = perf_counter() + 12
    while perf_counter() < deadline:
        data = await telemetry(client, event_id, headers)
        if data.get("preprocessed_at") is not None:
            return data
        require(data["state"] == "QUEUED", f"El evento {event_id} terminó en {data['state']} antes de preprocesarse.")
        await asyncio.sleep(0.2)
    raise RuntimeError(f"El evento {event_id} sigue pendiente de preprocesamiento.")


async def verify(settings: Settings) -> None:
    require(
        settings.mongodb_db_name == "syncpulse_dev" and bool(settings.mongodb_uri),
        "Configura el Atlas de desarrollo en .env.",
    )
    require(bool(settings.integration_secret), "Configura N8N_INTEGRATION_SECRET en .env.")
    run_id = f"t05-check-{uuid4().hex}"
    integration = {"X-Integration-Secret": settings.integration_secret}
    latencies: list[float] = []

    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=15, trust_env=False) as client:
        expect(await client.get("/api/v1/system/health"), 200)
        demo = await client.post("/api/v1/auth/demo-session", json={"role": "DEVELOPER"})
        expect(demo, 200)
        jwt_headers = {"Authorization": f"Bearer {demo.json()['access_token']}"}

        async def send(path: str, payload: dict) -> dict:
            started = perf_counter()
            response = await client.post(f"{INGEST}/{path}", json=payload, headers=integration)
            elapsed = (perf_counter() - started) * 1000
            latencies.append(elapsed)
            expect(response, 202)
            accepted = response.json()
            operation = "reenvío" if accepted["deduplicated"] else "nuevo"
            server_timing = response.headers.get("Server-Timing", "sin desglose del servidor")
            print(f"POST {path} {accepted['state']} ({operation}): {elapsed:.1f} ms [{server_timing}]")
            return accepted

        github = {
            "project_id": "corepay",
            "event_type": "PULL_REQUEST",
            "repo_full_name": "corepay/payments-api",
            "author": "corepay-carlos",
        }
        noise = {
            **github,
            "idempotency_key": f"{run_id}-noise",
            "external_ref": "synthetic-noise",
            "files": [{"filename": "README.md"}, {"filename": "pubspec.lock"}],
        }
        expect(await client.post(f"{INGEST}/github", json=noise), 401)
        first, second = await asyncio.gather(send("github", noise), send("github", noise))
        require(first["event_id"] == second["event_id"], "El reenvío creó otro ID de evento.")
        require(
            {first["deduplicated"], second["deduplicated"]} == {False, True},
            "Se esperaba un solo reenvío deduplicado.",
        )
        require(first["state"] == second["state"] == "IGNORED_NOISE", "README.md y pubspec.lock deben descartarse.")

        noise_path = f"{INGEST}/events/{first['event_id']}"
        expect(await client.get(noise_path), 401)
        noise_status = await telemetry(client, first["event_id"], jwt_headers)
        noise_ms = noise_status["stage_metrics"]["noise_filter_ms"]
        require(
            noise_ms < 20 and noise_status["preprocessed_at"] is None,
            "El prefiltro debe tardar menos de 20 ms y omitir el trabajo en segundo plano.",
        )
        print(f"OK README.md + pubspec.lock → IGNORED_NOISE en {noise_ms:.3f} ms de prefiltro")
        print(f"OK Reenvío concurrente conserva el mismo ID ({first['event_id']})")

        conversation = await send("conversations", {
            "project_id": "corepay",
            "idempotency_key": f"{run_id}-conversation",
            "external_ref": "synthetic-meeting",
            "source": "MEET",
            "text": "Elena y Sofía acuerdan revisar el contrato de pagos de CorePay.",
            "participants": ["Elena", "SOFIA@corepay.example", "Invitado de prueba"],
        })
        technical = await send("github", {
            **github,
            "idempotency_key": f"{run_id}-code",
            "external_ref": "synthetic-technical-change",
            "files": [
                {"filename": "src/payments.py", "patch": "+return payment_status\n" * 160},
                {"filename": "README.md"},
            ],
        })
        for event in (conversation, technical):
            require(event["state"] == "QUEUED", "Un evento relevante debe ser aceptado en QUEUED.")
            await wait_preprocessed(client, event["event_id"], jwt_headers)

    async with create_mongo_client(settings.mongodb_uri) as mongo:
        records = mongo[settings.mongodb_db_name].raw_events
        persisted = await records.count_documents({"project_id": "corepay", "idempotency_key": noise["idempotency_key"]})
        require(persisted == 1, "Atlas debe contener un único registro para la clave repetida.")
        conv_record = await records.find_one({"_id": ObjectId(conversation["event_id"])}, {"normalized": 1})
        code_record = await records.find_one({"_id": ObjectId(technical["event_id"])}, {"normalized": 1, "payload.files": 1})
        require(bool(conv_record) and bool(code_record), "Los eventos deben existir en el Atlas de desarrollo configurado.")
        participants = conv_record["normalized"]
        require(participants["member_ids"] == ["elena", "sofia"], "Falló la resolución de participantes de la conversación.")
        require(participants["unresolved_identities"] == ["Invitado de prueba"], "Falta el participante sin correspondencia.")
        code_metadata = code_record["normalized"]
        require(
            code_metadata["member_ids"] == ["carlos"] and code_metadata["module_ids"] == ["payments-api"],
            "Falló la resolución del autor o del módulo GitHub.",
        )
        files = code_record["payload"]["files"]
        require(
            [file["filename"] for file in files] == ["src/payments.py"] and len(files[0]["patch"].splitlines()) == 150,
            "El diff debe conservar solo el archivo relevante, hasta 150 líneas.",
        )

    print("OK Atlas conserva un registro por clave. Identidades, módulo y truncado verificados.")
    print(f"Eventos de prueba en Atlas con prefijo {run_id}")
    slowest = max(latencies)
    print(f"Tiempo total máximo de aceptación HTTP: {slowest:.1f} ms (incluye acceso a Atlas)")
    require(slowest < 300, "La verificación funcional pasó, pero el tiempo de aceptación superó el objetivo de 300 ms.")


def main() -> int:
    try:
        asyncio.run(verify(Settings.from_environment()))
    except RuntimeError as error:
        print(f"T-05 pendiente: {error}", file=sys.stderr)
        return 1
    except (httpx.RequestError, PyMongoError, KeyError, TypeError, ValueError):
        print("T-05 pendiente: revisa la API local, Atlas y la forma de las respuestas.", file=sys.stderr)
        return 1
    print("T-05 validada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
