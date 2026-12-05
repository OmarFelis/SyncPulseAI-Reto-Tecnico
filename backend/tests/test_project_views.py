import unittest
from collections import Counter
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bson import ObjectId
from pydantic import ValidationError

from app.models.topology import TopologyUpdate
from app.services.extraction_results import governance_impact
from app.services.impacts import persist_impact
from app.services.project_views import InvalidImpactTransition, build_graph, impact_detail, impact_transition
from scripts.seed_corepay import COREPAY

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def sample_impact() -> dict:
    event = {
        "_id": ObjectId(), "project_id": "corepay", "received_at": NOW,
        "payload": {"source": "MEET", "external_ref": "fixture"},
    }
    return governance_impact(event, "mobile-checkout", "sofia", "Sofía", "Acuerdo sin Sofía.")


class ProjectViewTests(unittest.TestCase):
    def test_graph_reflects_highest_active_severity_for_each_module(self):
        graph = build_graph(COREPAY, {
            "payments-api": Counter(CRITICAL_BLOCKER=1, WARNING=1),
            "mobile-checkout": Counter(WARNING=1),
        })
        nodes = {node.id: node for node in graph.nodes}
        self.assertEqual((nodes["payments-api"].color, nodes["payments-api"].active_impact_count), ("red", 2))
        self.assertEqual((nodes["mobile-checkout"].color, nodes["mobile-checkout"].active_impact_count), ("amber", 1))
        self.assertEqual(nodes["auth-service"].color, "green")
        self.assertIn(("mobile-checkout", "payments-api"), {(edge.source, edge.target) for edge in graph.edges})

    def test_terminal_transition_is_audited_and_retry_is_idempotent(self):
        fields = impact_transition("ACKNOWLEDGED", "RESOLVED_ALIGNED", "elena", NOW)
        self.assertEqual(fields, {
            "resolution_state": "RESOLVED_ALIGNED", "updated_at": NOW, "resolved_at": NOW, "resolved_by_member_id": "elena",
        })
        self.assertEqual(impact_transition("RESOLVED_ALIGNED", "RESOLVED_ALIGNED", "sofia", NOW), {})
        with self.assertRaises(InvalidImpactTransition):
            impact_transition("DISMISSED_FALSE_POSITIVE", "OPEN", "sofia", NOW)

    def test_governance_detail_resolves_legacy_module_and_serializes_event_id(self):
        impact = sample_impact()
        detail = impact_detail(impact)
        self.assertEqual(detail.target_module_id, "mobile-checkout")
        self.assertIsNone(detail.simulation_run_id)
        self.assertEqual(detail.evidence_timeline[0]["event_id"], str(impact["event_id"]))

    def test_impact_detail_includes_the_simulation_run_when_present(self):
        impact = sample_impact()
        impact["simulation_run_id"] = "run-t13"
        self.assertEqual(impact_detail(impact).simulation_run_id, "run-t13")

    def test_topology_rejects_unknown_module_owners(self):
        document = COREPAY.model_dump(exclude={"slug"})
        document["modules"][0]["owner_member_id"] = "unknown"
        with self.assertRaises(ValidationError):
            TopologyUpdate.model_validate(document)


class ImpactNotificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_card_creates_one_notification_and_active_replay_creates_none(self):
        impact = sample_impact()
        collection = SimpleNamespace(
            find_one=AsyncMock(side_effect=[None, None, None, {"_id": impact["_id"]}]),
            update_one=AsyncMock(return_value=SimpleNamespace(upserted_id=impact["_id"])),
        )
        notifications = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(upserted_id=impact["_id"])))
        database = SimpleNamespace(dependency_impacts=collection, notifications=notifications)
        await persist_impact(database, impact, None)
        await persist_impact(database, impact, None)
        notifications.update_one.assert_awaited_once()
        selector, update = notifications.update_one.await_args.args
        self.assertEqual(selector, {"_id": impact["_id"]})
        self.assertEqual(update["$setOnInsert"]["recipient_member_id"], "sofia")
        self.assertFalse(update["$setOnInsert"]["is_read"])

    async def test_stale_impact_is_checked_before_any_write(self):
        collection = SimpleNamespace(find_one=AsyncMock(return_value={"_id": "resolved"}), update_one=AsyncMock())
        await persist_impact(SimpleNamespace(dependency_impacts=collection), sample_impact(), None)
        collection.find_one.assert_awaited_once()
        collection.update_one.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
