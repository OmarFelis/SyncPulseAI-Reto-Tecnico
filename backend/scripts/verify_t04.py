"""Exercise both configured LLM roles and the embedding provider with demo data."""

import argparse
import asyncio
import sys
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict

from app.core.config import AISettings
from app.services.ai import open_ai_clients


class DemoAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Literal["corepay"]


async def verify_providers(settings: AISettings) -> None:
    async with open_ai_clients(settings) as (llm, embeddings):
        missing = await llm.missing_models()
        if missing:
            raise RuntimeError(f"Modelos configurados que faltan en /models: {', '.join(missing)}.")
        for role in ("extractor", "judge"):
            await llm.generate_json(
                role,
                DemoAnswer,
                system_prompt="Sigue exactamente el esquema JSON.",
                user_prompt='Devuelve exactamente este objeto JSON: {"answer":"corepay"}.',
            )
            print(f"OK Respuesta JSON validada para {role} ({llm.models[role]})")

        vector = await embeddings.embed("CorePay es un proyecto ficticio de pagos.")
        if len(vector) != 1024:
            raise RuntimeError("El vector debe tener 1024 dimensiones.")
        print(f"OK Embedding de {len(vector)} dimensiones ({embeddings.model})")


async def verify_api(settings: AISettings) -> None:
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=15) as client:
        path = "/api/v1/system/ai-status"
        unauthenticated = await client.get(path)
        if unauthenticated.status_code != 401:
            message = f"GET {path} sin JWT devolvió HTTP {unauthenticated.status_code}; se esperaba 401."
            if unauthenticated.status_code == 404:
                message += " Reinicia Uvicorn desde backend/ para cargar la ruta de T-04."
            raise RuntimeError(message)

        demo = await client.post("/api/v1/auth/demo-session", json={"role": "DEVELOPER"})
        if demo.status_code != 200:
            raise RuntimeError(f"La sesión demo respondió HTTP {demo.status_code}. Revisa la configuración de T-03.")
        token = demo.json()["access_token"]
        status = await client.get(path, headers={"Authorization": f"Bearer {token}"})
        if status.status_code != 200:
            raise RuntimeError(f"El endpoint ai-status autenticado respondió HTTP {status.status_code}.")
        status_data = status.json()
        if status_data.get("models") != {
            "extractor": settings.extractor_model,
            "judge": settings.judge_model,
        } or status_data.get("status") != "ok":
            raise RuntimeError("Reinicia la API con la misma configuración de IA que el verificador.")
        print("OK ai-status devuelve 401 sin JWT y 200 con una sesión válida")


async def verify(check_api: bool) -> None:
    settings = AISettings.from_environment()
    await verify_providers(settings)
    if check_api:
        await verify_api(settings)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-api", action="store_true", help="Comprueba también ai-status en la API local.")
    args = parser.parse_args()
    try:
        asyncio.run(verify(args.check_api))
    except (ValueError, RuntimeError) as error:
        print(f"T-04 pendiente: {error}", file=sys.stderr)
        return 1
    except (httpx.RequestError, KeyError):
        print("T-04 pendiente: revisa la sesión demo y la API local en 127.0.0.1:8000.", file=sys.stderr)
        return 1

    result = "Verificación de T-04 completada" if args.check_api else "Proveedores de T-04 verificados"
    print(f"{result} para la configuración actual.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
