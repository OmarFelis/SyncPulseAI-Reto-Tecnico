import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from pymongo import ReturnDocument

from app.models.ingest import EventState, GitHubEvent
from app.services.ingest import ProjectNotFound, accept_event
from app.services.topology import ProjectDirectory


EVENT = GitHubEvent.model_validate({
    "project_id": "corepay", "idempotency_key": "readme-update", "external_ref": "demo",
    "event_type": "COMMIT", "repo_full_name": "corepay/payments-api",
    "files": [{"filename": "README.md"}],
})


class IngestPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_accept_uses_one_upsert_that_leaves_the_unique_key_intact(self):
        async def persist(query, update, **options):
            self.assertEqual(query, {"project_id": "corepay", "idempotency_key": "readme-update"})
            self.assertTrue(options["upsert"])
            self.assertEqual(options["return_document"], ReturnDocument.AFTER)
            snapshot = update["$setOnInsert"]
            self.assertTrue(query.keys().isdisjoint(snapshot))
            return {"_id": snapshot["_id"], "state": snapshot["state"]}

        raw_events = SimpleNamespace(find_one_and_update=AsyncMock(side_effect=persist), find_one=AsyncMock())
        database = SimpleNamespace(raw_events=raw_events)
        directory = SimpleNamespace(contains=AsyncMock(return_value=True))

        result = await accept_event(database, EVENT, directory)
        self.assertEqual(result.event.state, EventState.IGNORED_NOISE)
        self.assertFalse(result.event.deduplicated)
        raw_events.find_one_and_update.assert_awaited_once()
        raw_events.find_one.assert_not_awaited()

    async def test_replay_returns_the_existing_id_and_state(self):
        event_id = ObjectId()
        raw_events = SimpleNamespace(find_one_and_update=AsyncMock(return_value={
            "_id": event_id, "state": EventState.COMPLETED.value,
        }))
        directory = SimpleNamespace(contains=AsyncMock(return_value=True))
        result = await accept_event(SimpleNamespace(raw_events=raw_events), EVENT, directory)

        self.assertEqual(result.event.event_id, str(event_id))
        self.assertEqual(result.event.state, EventState.COMPLETED)
        self.assertTrue(result.event.deduplicated)
        self.assertFalse(result.needs_processing)

    async def test_unknown_project_is_rejected_without_a_write(self):
        directory = SimpleNamespace(contains=AsyncMock(return_value=False))
        raw_events = SimpleNamespace(find_one_and_update=AsyncMock())
        with self.assertRaises(ProjectNotFound):
            await accept_event(SimpleNamespace(raw_events=raw_events), EVENT, directory)
        raw_events.find_one_and_update.assert_not_awaited()

    async def test_positive_project_cache_expires(self):
        directory = ProjectDirectory()
        lookup = AsyncMock(side_effect=[{"_id": ObjectId()}, None])
        database = SimpleNamespace(projects_topology=SimpleNamespace(find_one=lookup))

        with patch("app.services.topology.monotonic", return_value=100.0) as clock:
            self.assertTrue(await directory.contains(database, "corepay"))
            self.assertTrue(await directory.contains(database, "corepay"))
            lookup.assert_awaited_once()
            clock.return_value = 200.0
            self.assertFalse(await directory.contains(database, "corepay"))
        self.assertEqual(lookup.await_count, 2)
