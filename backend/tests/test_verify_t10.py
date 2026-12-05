import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bson import ObjectId

from scripts.verify_t10 import GITHUB_PROJECT_ID, check_source_event, retry_github_extraction


class SourceVerificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_github_event_with_saved_patch_is_rejected(self):
        events = SimpleNamespace(find_one=AsyncMock(return_value={
            "state": "FAILED", "error_code": "GITHUB_NO_MAPPED_PATCH",
            "payload": {"files": [{"patch": "-old\n+new"}]},
        }))
        with self.assertRaisesRegex(RuntimeError, r"terminó en FAILED \(GITHUB_NO_MAPPED_PATCH\)"):
            await check_source_event(SimpleNamespace(raw_events=events), str(ObjectId()), "GITHUB", 1)
        events.find_one.assert_awaited_once()

    async def test_queued_event_is_checked_again_until_completed(self):
        events = SimpleNamespace(find_one=AsyncMock(side_effect=[
            {"state": "QUEUED", "payload": {"files": [{"patch": "-old\n+new"}]}},
            {"state": "COMPLETED"},
        ]))
        with patch("scripts.verify_t10.asyncio.sleep", new_callable=AsyncMock):
            await check_source_event(SimpleNamespace(raw_events=events), str(ObjectId()), "GITHUB", 1)
        self.assertEqual(events.find_one.await_count, 2)

    async def test_ignored_github_event_does_not_pass_technical_fixture(self):
        events = SimpleNamespace(find_one=AsyncMock(return_value={"state": "IGNORED_NOISE"}))
        with self.assertRaisesRegex(RuntimeError, "terminó en IGNORED_NOISE"):
            await check_source_event(SimpleNamespace(raw_events=events), str(ObjectId()), "GITHUB", 1)

    async def test_retry_requeues_legacy_schema_failure_for_the_same_event(self):
        event_id = ObjectId()
        detail = "LLM: la salida no cumple el esquema después de 3 intentos."
        events = SimpleNamespace(find_one=AsyncMock(return_value={
            "state": "FAILED", "error_code": "EXTRACTION_PROVIDER_ERROR", "error_detail": detail,
        }), update_one=AsyncMock())
        database = SimpleNamespace(raw_events=events)
        settings = SimpleNamespace(mongodb_db_name="syncpulse_dev", mongodb_uri="unused")

        @asynccontextmanager
        async def resource(value):
            yield value

        with (
            patch("scripts.verify_t10.create_mongo_client", return_value=resource({"syncpulse_dev": database})),
            patch("scripts.verify_t10.AISettings.from_environment", return_value=None),
            patch("scripts.verify_t10.open_ai_clients", return_value=resource(("llm", "embeddings"))),
            patch("scripts.verify_t10.process_pipeline", new_callable=AsyncMock) as process,
            patch("scripts.verify_t10.check_source_event", new_callable=AsyncMock) as check,
        ):
            await retry_github_extraction(settings, str(event_id), 200)

        query, update = events.update_one.await_args.args
        self.assertEqual(query, {
            "_id": event_id, "project_id": GITHUB_PROJECT_ID, "source": "GITHUB", "state": "FAILED",
            "error_code": "EXTRACTION_PROVIDER_ERROR", "error_detail": detail,
        })
        self.assertEqual(update["$set"], {"state": "QUEUED"})
        process.assert_awaited_once_with(database, str(event_id), "llm", "embeddings")
        check.assert_awaited_once_with(database, str(event_id), "GITHUB", 200)
