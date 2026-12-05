import json
import unittest
from dataclasses import replace
from typing import Literal
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import BaseModel, ConfigDict

from app.core.config import AISettings
from app.services.ai import AIProviderError, EmbeddingClient, LLMGateway, MAX_SCHEMA_ATTEMPTS, ProviderRequestTooLarge

SETTINGS = AISettings(
    llm_base_url="https://llm.example/v1",
    llm_api_key="llm-test-key",
    extractor_model="extractor-test",
    judge_model="judge-test",
    timeout_seconds=10,
    embedding_base_url="https://embeddings.example/v1",
    embedding_api_key="embedding-test-key",
    embedding_model="embedding-test",
    embedding_dimensions=1024,
)


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["MATCH"]


def completion(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def test_retries_a_response_that_fails_pydantic(self):
        payloads = []

        def provider(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            payloads.append(json.loads(request.content))
            return completion('{"verdict":"INVALID"}' if len(payloads) == 1 else '{"verdict":"MATCH"}')

        async with httpx.AsyncClient(base_url=SETTINGS.llm_base_url, transport=httpx.MockTransport(provider)) as http:
            output = await LLMGateway(http, SETTINGS).generate_json(
                "judge", Verdict, system_prompt="Return JSON.", user_prompt="Compare two demo records."
            )

        self.assertEqual(output.verdict, "MATCH")
        self.assertEqual(len(payloads), 2)
        self.assertEqual(payloads[0]["model"], "judge-test")
        self.assertEqual(payloads[0]["response_format"], {"type": "json_object"})
        self.assertIn("Corrige", payloads[1]["messages"][0]["content"])

    async def test_stops_after_the_schema_retry_limit(self):
        requests = []

        def provider(request):
            requests.append(request)
            return completion("not JSON")

        async with httpx.AsyncClient(base_url=SETTINGS.llm_base_url, transport=httpx.MockTransport(provider)) as http:
            with self.assertRaisesRegex(AIProviderError, "no cumple el esquema"):
                await LLMGateway(http, SETTINGS).generate_json(
                    "extractor", Verdict, system_prompt="Return JSON.", user_prompt="Read a demo record."
                )

        self.assertEqual(len(requests), MAX_SCHEMA_ATTEMPTS)

    async def test_groq_judge_requests_strict_schema_and_can_fall_back(self):
        payloads = []

        def provider(request):
            payloads.append(json.loads(request.content))
            if len(payloads) == 1:
                return httpx.Response(400, json={"error": {"param": "response_format", "message": "private input"}})
            return completion('{"verdict":"MATCH"}')

        async with httpx.AsyncClient(base_url="https://api.groq.com/openai/v1", transport=httpx.MockTransport(provider)) as http:
            gateway = LLMGateway(http, replace(SETTINGS, judge_model="openai/gpt-oss-20b"))
            result = await gateway.generate_json("judge", Verdict, system_prompt="Return JSON.", user_prompt="Demo.")

        self.assertEqual(result.verdict, "MATCH")
        strict = payloads[0]["response_format"]
        self.assertEqual(strict["type"], "json_schema")
        self.assertIs(strict["json_schema"]["strict"], True)
        self.assertEqual(payloads[0]["reasoning_effort"], "low")
        self.assertEqual(payloads[1]["response_format"], {"type": "json_object"})

    async def test_extractor_can_opt_in_to_strict_schema_on_supported_groq_model(self):
        payloads = []

        def provider(request):
            payloads.append(json.loads(request.content))
            return completion('{"verdict":"MATCH"}')

        settings = replace(SETTINGS, extractor_model="openai/gpt-oss-20b")
        for url in ("https://api.groq.com/openai/v1", SETTINGS.llm_base_url):
            async with httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(provider)) as http:
                result = await LLMGateway(http, settings).generate_json(
                    "extractor", Verdict, system_prompt="Return JSON.", user_prompt="Demo.", prefer_strict=True,
                )
            self.assertEqual(result.verdict, "MATCH")

        self.assertEqual(payloads[0]["response_format"]["type"], "json_schema")
        self.assertIs(payloads[0]["response_format"]["json_schema"]["strict"], True)
        self.assertEqual(payloads[1]["response_format"], {"type": "json_object"})

    async def test_llm_retries_rate_limit_using_retry_after(self):
        requests = []

        def provider(request):
            requests.append(request)
            if len(requests) == 1:
                return httpx.Response(429, headers={"Retry-After": "2"})
            return completion('{"verdict":"MATCH"}')

        with patch("app.services.ai.asyncio.sleep", new_callable=AsyncMock) as sleep:
            async with httpx.AsyncClient(base_url=SETTINGS.llm_base_url, transport=httpx.MockTransport(provider)) as http:
                result = await LLMGateway(http, SETTINGS).generate_json(
                    "judge", Verdict, system_prompt="Return JSON.", user_prompt="Demo.",
                )

        self.assertEqual(result.verdict, "MATCH")
        self.assertEqual(len(requests), 2)
        sleep.assert_awaited_once_with(2.0)

    async def test_llm_retries_provider_rejection_of_generated_json(self):
        requests = []

        def provider(request):
            requests.append(request)
            if len(requests) == 1:
                return httpx.Response(400, json={"error": {"code": "json_validate_failed", "failed_generation": "private"}})
            return completion('{"verdict":"MATCH"}')

        async with httpx.AsyncClient(base_url=SETTINGS.llm_base_url, transport=httpx.MockTransport(provider)) as http:
            result = await LLMGateway(http, SETTINGS).generate_json(
                "judge", Verdict, system_prompt="Return JSON.", user_prompt="Demo.",
            )

        self.assertEqual(result.verdict, "MATCH")
        self.assertEqual(len(requests), 2)
        self.assertNotIn(b"private", requests[1].content)

    async def test_lists_models_and_detects_unavailable_role(self):
        def provider(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.path, "/v1/models")
            return httpx.Response(200, json={"data": [{"id": "extractor-test"}]})

        async with httpx.AsyncClient(base_url=SETTINGS.llm_base_url, transport=httpx.MockTransport(provider)) as http:
            self.assertEqual(await LLMGateway(http, SETTINGS).missing_models(), ["judge-test"])
            same_model = replace(SETTINGS, judge_model=SETTINGS.extractor_model)
            self.assertEqual(await LLMGateway(http, same_model).missing_models(), [])

    async def test_embedding_validates_dimensions(self):
        for size in (1024, 1023):
            with self.subTest(size=size):
                def provider(request):
                    self.assertEqual(request.url.path, "/v1/embeddings")
                    self.assertEqual(json.loads(request.content), {
                        "model": SETTINGS.embedding_model, "input": ["demo"], "dimensions": 1024,
                    })
                    return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.2] * size}]})

                async with httpx.AsyncClient(
                    base_url=SETTINGS.embedding_base_url, transport=httpx.MockTransport(provider)
                ) as http:
                    embeddings = EmbeddingClient(http, SETTINGS)
                    if size == 1024:
                        self.assertEqual(len(await embeddings.embed("demo")), 1024)
                    else:
                        with self.assertRaisesRegex(AIProviderError, "se recibieron 1023"):
                            await embeddings.embed("demo")

    async def test_provider_errors_do_not_expose_response_body(self):
        def provider(request):
            return httpx.Response(401, json={"error": "credential in response body"})

        async with httpx.AsyncClient(base_url=SETTINGS.llm_base_url, transport=httpx.MockTransport(provider)) as http:
            with self.assertRaises(AIProviderError) as error:
                await LLMGateway(http, SETTINGS).missing_models()

        self.assertEqual(str(error.exception), "LLM: HTTP 401 del proveedor.")

    async def test_413_is_reported_separately_without_retrying_the_same_request(self):
        requests = []

        def provider(request):
            requests.append(request)
            return httpx.Response(413, json={"error": "private provider detail"})

        async with httpx.AsyncClient(base_url=SETTINGS.llm_base_url, transport=httpx.MockTransport(provider)) as http:
            with self.assertRaisesRegex(ProviderRequestTooLarge, r"^LLM: HTTP 413 del proveedor\.$"):
                await LLMGateway(http, SETTINGS).generate_json(
                    "extractor", Verdict, system_prompt="Return JSON.", user_prompt="Large patch.",
                )
        self.assertEqual(len(requests), 1)
