import asyncio
import json
from contextlib import asynccontextmanager
from math import isfinite
from typing import Annotated, Literal, TypeVar

import httpx
from pydantic import BaseModel, Field, StrictInt, ValidationError

from app.core.config import AISettings

ModelRole = Literal["extractor", "judge"]
Schema = TypeVar("Schema", bound=BaseModel)
MAX_SCHEMA_ATTEMPTS = 3
GROQ_STRUCTURED_MODELS = {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}


class AIProviderError(RuntimeError):
    """Provider failure with a message safe to expose to the application."""


class InvalidProviderOutput(AIProviderError):
    """Provider response that does not follow the expected schema."""


class RejectedResponseFormat(AIProviderError):
    """Provider rejected the response-format parameter before generation."""


class ProviderRequestTooLarge(AIProviderError):
    """Provider rejected the size of the request."""


class CompletionMessage(BaseModel):
    content: str | None = None


class CompletionChoice(BaseModel):
    message: CompletionMessage


class CompletionResponse(BaseModel):
    choices: list[CompletionChoice] = Field(min_length=1)


class ListedModel(BaseModel):
    id: str


class ModelListResponse(BaseModel):
    data: list[ListedModel]


class EmbeddingData(BaseModel):
    index: StrictInt
    embedding: list[Annotated[float, Field(strict=True, allow_inf_nan=False)]]


class EmbeddingResponse(BaseModel):
    data: list[EmbeddingData] = Field(min_length=1, max_length=1)


def response_format_error(response: httpx.Response) -> AIProviderError | None:
    if response.status_code not in {400, 422}:
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    detail = body.get("error") if isinstance(body, dict) else None
    if not isinstance(detail, dict):
        return None
    if detail.get("code") == "json_validate_failed":
        return InvalidProviderOutput(f"LLM: el proveedor rechazó el JSON generado (HTTP {response.status_code}).")
    message = str(detail.get("message", "")).lower()
    if (
        detail.get("code") in ("invalid_json_schema", "invalid_response_format")
        or detail.get("param") in ("response_format", "response_format.json_schema")
        or any(phrase in message for phrase in ("invalid schema", "invalid json schema", "unsupported schema", "invalid response_format"))
    ):
        return RejectedResponseFormat(f"LLM: el proveedor rechazó el formato solicitado (HTTP {response.status_code}).")
    return None


def rate_limit_delay(response: httpx.Response, attempt: int) -> float | None:
    try:
        delay = float(response.headers.get("Retry-After", 2 ** attempt))
    except ValueError:
        return float(2 ** attempt)
    return max(delay, 0.0) if isfinite(delay) and delay <= 60 else None


async def request_provider(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    schema: type[Schema],
    *,
    service: str,
    payload: dict | None = None,
    timeout_seconds: float | None = None,
    retry_rate_limit: bool = False,
) -> Schema:
    options = {"timeout": timeout_seconds} if timeout_seconds is not None else {}
    attempts = 3 if retry_rate_limit else 1
    for attempt in range(attempts):
        try:
            response = await client.request(method, path, json=payload, **options)
        except httpx.TimeoutException:
            raise AIProviderError(f"{service}: el proveedor agotó el tiempo de espera.") from None
        except httpx.RequestError:
            raise AIProviderError(f"{service}: no se pudo conectar con el proveedor.") from None

        if response.status_code == 429 and attempt + 1 < attempts:
            delay = rate_limit_delay(response, attempt)
            if delay is not None:
                await asyncio.sleep(delay)
                continue
        break

    if not response.is_success:
        if response.status_code == 413:
            raise ProviderRequestTooLarge(f"{service}: HTTP 413 del proveedor.")
        if path == "chat/completions":
            format_error = response_format_error(response)
            if format_error is not None:
                raise format_error
        raise AIProviderError(f"{service}: HTTP {response.status_code} del proveedor.")

    try:
        return schema.model_validate_json(response.content, strict=True)
    except ValidationError:
        raise InvalidProviderOutput(f"{service}: la respuesta del proveedor tiene un formato inesperado.") from None


class LLMGateway:
    def __init__(self, client: httpx.AsyncClient, settings: AISettings):
        self.client = client
        self.models: dict[ModelRole, str] = {
            "extractor": settings.extractor_model,
            "judge": settings.judge_model,
        }
        self.status_timeout = min(settings.timeout_seconds, 5.0)

    async def missing_models(self) -> list[str]:
        model_list = await request_provider(
            self.client, "GET", "models", ModelListResponse,
            service="LLM", timeout_seconds=self.status_timeout,
        )
        available = {model.id for model in model_list.data}
        return sorted(set(self.models.values()) - available)

    async def generate_json(
        self, role: ModelRole, schema: type[Schema], *, system_prompt: str, user_prompt: str, prefer_strict: bool = False,
    ) -> Schema:
        json_schema = schema.model_json_schema()
        model = self.models[role]
        structured = (
            (role == "judge" or prefer_strict)
            and self.client.base_url.host == "api.groq.com"
            and model in GROQ_STRUCTURED_MODELS
        )
        json_object_instructions = (
            f"{system_prompt}\nDevuelve un único objeto JSON válido según este esquema:\n"
            f"{json.dumps(json_schema, ensure_ascii=False, separators=(',', ':'))}"
        )
        instructions = f"{system_prompt}\nDevuelve un único objeto JSON según el esquema solicitado." if structured else json_object_instructions
        system_message = {"role": "system", "content": instructions}
        payload = {
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [system_message, {"role": "user", "content": user_prompt}],
        }
        if structured:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "strict": True, "schema": json_schema},
            }
            payload["reasoning_effort"] = "low"

        problem = "formato inválido"
        for _ in range(MAX_SCHEMA_ATTEMPTS):
            try:
                completion = await request_provider(
                    self.client, "POST", "chat/completions", CompletionResponse,
                    service="LLM", payload=payload, retry_rate_limit=True,
                )
                return schema.model_validate_json(completion.choices[0].message.content or "", strict=True)
            except RejectedResponseFormat as error:
                if not structured:
                    raise
                structured = False
                problem = str(error)
                payload["response_format"] = {"type": "json_object"}
                instructions = json_object_instructions
            except ValidationError as error:
                problem = ", ".join(sorted({entry["type"] for entry in error.errors(include_input=False)}))
            except InvalidProviderOutput as error:
                problem = str(error)
            system_message["content"] = f"{instructions}\nCorrige el formato anterior y respeta el esquema."

        raise InvalidProviderOutput(
            f"LLM: la salida no cumple el esquema después de {MAX_SCHEMA_ATTEMPTS} intentos ({problem})."
        )


class EmbeddingClient:
    def __init__(self, client: httpx.AsyncClient, settings: AISettings):
        self.client = client
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions

    async def embed(self, text: str) -> list[float]:
        if not text.strip():
            raise ValueError("El texto del embedding debe contener al menos un carácter visible.")
        result = await request_provider(
            self.client,
            "POST",
            "embeddings",
            EmbeddingResponse,
            service="Embeddings",
            payload={"model": self.model, "input": [text], "dimensions": self.dimensions},
        )
        item = result.data[0]
        if item.index != 0:
            raise AIProviderError("Embeddings: el vector no corresponde al texto solicitado.")
        if len(item.embedding) != self.dimensions:
            raise AIProviderError(
                f"Embeddings: se esperaban {self.dimensions} dimensiones y se recibieron {len(item.embedding)}."
            )
        return item.embedding


def provider_client(base_url: str, api_key: str, timeout_seconds: float, variable: str) -> httpx.AsyncClient:
    try:
        url = httpx.URL(base_url)
    except httpx.InvalidURL:
        raise ValueError(f"{variable} requiere una URL HTTP(S) válida.") from None
    if url.scheme not in {"http", "https"} or not url.host or url.query or url.fragment:
        raise ValueError(f"{variable} requiere una URL base HTTP(S) sin query ni fragmento.")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    return httpx.AsyncClient(base_url=url, headers=headers, timeout=timeout_seconds)


@asynccontextmanager
async def open_ai_clients(settings: AISettings):
    async with provider_client(
        settings.llm_base_url, settings.llm_api_key, settings.timeout_seconds, "LLM_BASE_URL"
    ) as llm_http:
        async with provider_client(
            settings.embedding_base_url, settings.embedding_api_key,
            settings.timeout_seconds, "EMBEDDING_BASE_URL",
        ) as embedding_http:
            yield LLMGateway(llm_http, settings), EmbeddingClient(embedding_http, settings)
