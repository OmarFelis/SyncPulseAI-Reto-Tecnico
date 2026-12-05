import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bson import ObjectId

from app.models.ingest import ConversationEvent, EventState, GitHubEvent
from app.models.simulation import Scenario, SimulationRequest
from app.services.cross_candidates import vector_pipeline
from app.services.simulation import accept_simulation, clear_finished_simulations, process_simulation
from app.services.simulation_scenarios import scenario_events


NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


class ScenarioTests(unittest.TestCase):
    def test_curated_scenarios_order_events_and_use_unique_keys(self):
        for scenario, event_types in {
            Scenario.DRIFT_AND_BLINDSPOT: [ConversationEvent, GitHubEvent],
            Scenario.DUPLICATE_SILENT_WIP: [GitHubEvent, GitHubEvent],
            Scenario.DEDUP_AND_EVOLUTION: [ConversationEvent, GitHubEvent, GitHubEvent, ConversationEvent],
        }.items():
            with self.subTest(scenario=scenario):
                events = scenario_events(scenario, "corepay", "test-run", NOW)
                self.assertEqual([type(event) for event in events], event_types)
                self.assertEqual(len({event.idempotency_key for event in events}), len(events))
                self.assertTrue(all(first.occurred_at < second.occurred_at for first, second in zip(events, events[1:])))

    def test_vector_results_and_live_events_are_scoped_to_their_run(self):
        trigger = {"project_id": "corepay", "event_id": ObjectId(), "occurred_at": NOW, "embedding": [0.0] * 1024}
        self.assertIsNone(vector_pipeline(trigger)[1]["$match"]["simulation_run_id"])
        self.assertEqual(vector_pipeline({**trigger, "simulation_run_id": "example"})[1]["$match"]["simulation_run_id"], "example")


class SimulationTests(unittest.IsolatedAsyncioTestCase):
    async def test_acceptance_persists_a_queued_batch_for_a_demo_project(self):
        projects = SimpleNamespace(find_one=AsyncMock(return_value={"_id": ObjectId()}))
        raw_events = SimpleNamespace(insert_many=AsyncMock())
        database = SimpleNamespace(projects_topology=projects, raw_events=raw_events)
        request = SimulationRequest(scenario=Scenario.DEDUP_AND_EVOLUTION)
        run = await accept_simulation(database, request, NOW)
        projects.find_one.assert_awaited_once_with({"slug": "corepay", "is_demo": True}, {"_id": 1})
        raw_events.insert_many.assert_awaited_once()
        documents, = raw_events.insert_many.await_args.args
        self.assertEqual(run.event_ids, [str(document["_id"]) for document in documents])
        self.assertEqual({document["simulation_run_id"] for document in documents}, {run.run_id})
        self.assertEqual({document["state"] for document in documents}, {EventState.QUEUED})

    async def test_processing_stops_after_a_failed_event(self):
        raw_events = SimpleNamespace(
            insert_many=AsyncMock(), find_one=AsyncMock(return_value={"state": "FAILED"}), update_many=AsyncMock(),
        )
        database = SimpleNamespace(
            projects_topology=SimpleNamespace(find_one=AsyncMock(return_value={"_id": ObjectId()})),
            raw_events=raw_events,
        )
        run = await accept_simulation(database, SimulationRequest(scenario=Scenario.DEDUP_AND_EVOLUTION), NOW)
        with patch("app.services.simulation.process_pipeline", new_callable=AsyncMock) as process:
            await process_simulation(database, "corepay", run, NOW, False, None, None)
        process.assert_awaited_once_with(database, run.event_ids[0], None, None)
        raw_events.update_many.assert_awaited_once_with(
            {"project_id": "corepay", "simulation_run_id": run.run_id, "state": EventState.QUEUED},
            {"$set": {"state": EventState.FAILED, "error_code": "SIMULATION_PREVIOUS_EVENT_FAILED"}},
        )

    async def test_reset_only_deletes_finished_simulations_within_project(self):
        complete, active = ObjectId(), ObjectId()

        async def previous_events():
            yield {"_id": complete, "simulation_run_id": "finished", "state": "COMPLETED"}
            yield {"_id": active, "simulation_run_id": "running", "state": "CROSSING"}

        class Session:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def with_transaction(self, callback):
                await callback(self)

        session = Session()
        impacts = SimpleNamespace(
            find=Mock(return_value=SimpleNamespace(to_list=AsyncMock(return_value=[{"_id": "impact"}]))),
            delete_many=AsyncMock(),
        )
        database = SimpleNamespace(
            client=SimpleNamespace(start_session=Mock(return_value=session)),
            raw_events=SimpleNamespace(find=Mock(return_value=previous_events()), delete_many=AsyncMock()),
            dependency_impacts=impacts, notifications=SimpleNamespace(delete_many=AsyncMock()),
            meeting_audits=SimpleNamespace(delete_many=AsyncMock()), knowledge_atoms=SimpleNamespace(delete_many=AsyncMock()),
        )
        await clear_finished_simulations(database, "corepay", NOW)
        database.raw_events.find.assert_called_once_with(
            {"project_id": "corepay", "simulation_run_id": {"$type": "string"}, "received_at": {"$lt": NOW}},
            {"simulation_run_id": 1, "state": 1},
        )
        database.raw_events.delete_many.assert_awaited_once_with(
            {"project_id": "corepay", "simulation_run_id": "finished", "_id": {"$in": [complete]}}, session=session,
        )
        database.notifications.delete_many.assert_awaited_once_with(
            {"project_id": "corepay", "impact_id": {"$in": ["impact"]}}, session=session,
        )


if __name__ == "__main__":
    unittest.main()
