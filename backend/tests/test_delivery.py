import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pydantic import ValidationError

from app.models.delivery import DeliveryCallback, DeliveryClaim
from app.services.delivery import DeliveryConflict, claim_delivery, confirm_delivery, delivery_message
from app.services.impacts import record_impact_notification

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
TOKEN = "a" * 32


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_outbox_only_queues_new_non_simulated_critical_alerts(self):
        collection = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(upserted_id="impact")))
        database = SimpleNamespace(notifications=collection)
        critical = {
            "_id": "impact", "project_id": "corepay", "impact_category": "GOVERNANCE_GAP",
            "severity": "CRITICAL_BLOCKER", "affected_side": {"owner_member_id": "carlos"}, "occurred_at": NOW,
        }
        cases = [
            (critical, False, "PENDING", True),
            ({**critical, "severity": "WARNING"}, False, "SKIPPED_LOW_SEVERITY", False),
            ({**critical, "simulation_run_id": "demo"}, False, "PENDING", False),
            (critical, True, None, False),
        ]
        for impact, historical, status, queued in cases:
            with self.subTest(impact=impact, historical=historical):
                await record_impact_notification(database, impact, historical=historical)
                inserted = collection.update_one.await_args.args[1]["$setOnInsert"]
                self.assertEqual(inserted.get("external_delivery", {}).get("status"), status)
                self.assertEqual("dispatch" in inserted, queued)

    async def test_claim_can_be_retried_only_by_the_same_n8n_execution(self):
        collection = SimpleNamespace(
            update_one=AsyncMock(side_effect=[SimpleNamespace(modified_count=count) for count in (1, 0, 0)]),
            find_one=AsyncMock(return_value={
                "dispatch": {"claim_id": "exec-1"}, "external_delivery": {"status": "PENDING"},
            }),
        )
        database = SimpleNamespace(notifications=collection)
        own = DeliveryClaim(token=TOKEN, claim_id="exec-1")
        self.assertTrue(await claim_delivery(database, "notif", own))
        self.assertTrue(await claim_delivery(database, "notif", own))
        self.assertFalse(await claim_delivery(database, "notif", DeliveryClaim(token=TOKEN, claim_id="exec-2")))

    async def test_callback_is_idempotent_and_conflicting_callback_is_rejected(self):
        stored = {"external_delivery": {"status": "SENT", "provider_message_id": "gmail-id", "finished_at": NOW}}
        collection = SimpleNamespace(find_one_and_update=AsyncMock(side_effect=[stored, None, None]), find_one=AsyncMock(return_value=stored))
        database = SimpleNamespace(notifications=SimpleNamespace(with_options=lambda **_: collection))
        sent = DeliveryCallback(token=TOKEN, claim_id="exec-1", status="SENT", provider_message_id="gmail-id")
        self.assertEqual(await confirm_delivery(database, "notif", sent), await confirm_delivery(database, "notif", sent))
        with self.assertRaises(DeliveryConflict):
            await confirm_delivery(database, "notif", DeliveryCallback(token=TOKEN, claim_id="exec-1", status="FAILED"))
        selector, _ = collection.find_one_and_update.await_args.args
        self.assertEqual((selector["dispatch.token"], selector["dispatch.claim_id"]), (TOKEN, "exec-1"))

    def test_callback_requires_provider_id_and_message_contains_literal_evidence_and_link(self):
        with self.assertRaises(ValidationError):
            DeliveryCallback(token=TOKEN, claim_id="exec-1", status="SENT")
        notification = {
            "_id": "notif", "project_id": "Core Pay", "impact_id": "impact", "dispatch": {"token": TOKEN},
            "module_id": "payments-api", "impact_category": "SPEC_CODE_DRIFT",
        }
        impact = {
            "origin_side": {"verbatim_snippet": "+ return 200"},
            "affected_side": {"verbatim_snippet": "Debe devolver 422."},
            "actionable_recommendation": "Corregir el contrato.",
        }
        message = delivery_message(notification, impact, "test@example.org", "https://app.example.org")
        self.assertIn("https://app.example.org/projects/Core%20Pay/dependencies/impact", message["message"])
        self.assertIn("+ return 200", message["message"])
        self.assertIn("Debe devolver 422.", message["message"])
        web_message = delivery_message(
            notification, impact, "test@example.org", "https://api.example.org/api/v1",
            "https://demo.example.org",
        )
        self.assertIn("https://demo.example.org/?project=Core+Pay&impact=impact", web_message["message"])


if __name__ == "__main__":
    unittest.main()
