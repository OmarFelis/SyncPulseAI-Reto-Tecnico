import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bson import ObjectId

from app.models.extraction import ConversationExtraction, GitHubExtraction, LocatedGitHubExtraction
from app.models.ingest import EventState
from app.services.ai import InvalidProviderOutput, ProviderRequestTooLarge
from app.services.extraction import extract_github_result, process_event
from app.services.extraction_results import ExtractionRejected, ExtractionResult, conversation_result, github_result, patch_context
from app.services.simulation_scenarios import duplicate_patch
from scripts.seed_corepay import COREPAY

DECISION = "Se aprueba exigir payment_status en mobile-checkout."
ACTION = "Hay que actualizar la guía, queda pendiente asignar responsable."
PATCH = "-    payment_status: str | None\n+    payment_status: str\n"


class ExtractionTests(unittest.TestCase):
    def test_owner_absence_and_clarity_use_only_grounded_evidence(self):
        event = {
            "_id": ObjectId(), "project_id": "corepay", "received_at": datetime.now(timezone.utc),
            "payload": {"source": "MEET", "external_ref": "meeting-test", "text": f"{DECISION}\n{ACTION}"},
            "normalized": {"member_ids": ["elena", "carlos"]},
        }
        extracted = ConversationExtraction.model_validate({
            "executive_summary": "Se aprueba un cambio de contrato.",
            "governance_smells": [
                {"reason": "No se asigna responsable", "verbatim_snippet": ACTION, "kind": "ORPHAN_ACTION"},
                {"reason": "Sin evidencia", "verbatim_snippet": "Frase ausente", "kind": "AMBIGUOUS_SCOPE"},
            ],
            "module_decisions": [
                {"reason": "Cambio aprobado", "verbatim_snippet": DECISION, "module_id": "mobile-checkout",
                 "canonical_statement": "Payment status será obligatorio en mobile-checkout."},
                {"reason": "Cambio inventado", "verbatim_snippet": "Frase ausente", "module_id": "auth-service",
                 "canonical_statement": "Se cambia la autenticación."},
            ],
            "extracted_atoms": [],
        })
        result = conversation_result(event, COREPAY, extracted)
        self.assertEqual(result.audit["clarity_score"], 65)
        self.assertEqual([item["member_id"] for item in result.audit["missing_stakeholders"]], ["sofia"])
        self.assertEqual(len(result.atoms), 1)
        self.assertEqual(result.atoms[0]["evidence"]["verbatim_snippet"], DECISION)
        self.assertEqual(result.impacts[0]["impact_category"], "GOVERNANCE_GAP")
        self.assertEqual(result.impacts[0]["affected_side"]["module_id"], "mobile-checkout")

        event["normalized"]["member_ids"].append("sofia")
        attended = conversation_result(event, COREPAY, extracted)
        self.assertEqual(attended.audit["clarity_score"], 85)
        self.assertEqual(attended.impacts, [])

    def test_github_technical_atom_must_match_the_patch_and_module(self):
        event = {
            "_id": ObjectId(), "project_id": "corepay", "received_at": datetime.now(timezone.utc),
            "payload": {"external_ref": "pr-test"},
        }
        files = [{"filename": "src/payments.py", "patch": PATCH, "module_ids": ["payments-api"]}]
        output = {
            "reason": "Contrato", "verbatim_snippet": "+    payment_status: str", "file_path": "src/payments.py",
            "is_internal_noise": False,
            "extracted_atoms": [{
                "reason": "El campo pasa a ser obligatorio", "verbatim_snippet": "-    payment_status: str | None",
                "file_path": "src/payments.py", "primary_module_id": "payments-api",
                "canonical_statement": "El contrato exige payment_status.",
            }],
        }
        result = github_result(event, files, GitHubExtraction.model_validate(output))
        self.assertEqual(result.atoms[0]["origin_domain"], "CODE")
        self.assertEqual(result.atoms[0]["primary_module_id"], "payments-api")
        self.assertEqual(result.atoms[0]["evidence"]["verbatim_snippet"], "-    payment_status: str | None")
        self.assertEqual(result.atoms[0]["evidence"]["context_snippet"], PATCH)
        output["extracted_atoms"][0]["primary_module_id"] = "auth-service"
        with self.assertRaisesRegex(ExtractionRejected, "GITHUB_NO_GROUNDED_ATOMS"):
            github_result(event, files, GitHubExtraction.model_validate(output))

        output["extracted_atoms"] = []
        output["is_internal_noise"] = True
        ignored = github_result(event, files, GitHubExtraction.model_validate(output))
        self.assertEqual(ignored.state, EventState.IGNORED_NOISE)
        self.assertEqual(ignored.atoms, [])


class ExtractionClaimTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_the_winning_claim_invokes_the_extractor(self):
        event_id = ObjectId()
        raw_events = SimpleNamespace(find_one_and_update=AsyncMock(side_effect=[{"_id": event_id}, None]))
        database = SimpleNamespace(raw_events=raw_events)
        with (
            patch("app.services.extraction.preprocess_event", new_callable=AsyncMock),
            patch("app.services.extraction.extract_and_embed", new_callable=AsyncMock) as infer,
            patch("app.services.extraction.publish_results", new_callable=AsyncMock) as publish,
        ):
            infer.return_value = ExtractionResult()
            await process_event(database, str(event_id), None, None)
            await process_event(database, str(event_id), None, None)
        infer.assert_awaited_once()
        publish.assert_awaited_once()


class GitHubGroundingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.event = {
            "_id": ObjectId(), "project_id": "corepay", "received_at": datetime.now(timezone.utc),
            "payload": {"external_ref": "auth-pr"},
        }
        self.patch = duplicate_patch("respuesta_autenticacion", "id_correlacion")
        self.files = [{"filename": "src/auth_response.py", "module_ids": ["auth-service"], "patch": self.patch}]
        self.technical_change = {
            "reason": "El encabezado cambia la respuesta pública.",
            "primary_module_id": "auth-service",
            "canonical_statement": "auth-service devuelve X-Correlation-ID.",
        }

    def literal_analysis(self, quote: str) -> GitHubExtraction:
        return GitHubExtraction.model_validate({
            "reason": "Cambia el contrato de respuesta.", "is_internal_noise": False,
            "file_path": "src/auth_response.py", "verbatim_snippet": quote,
            "extracted_atoms": [{
                **self.technical_change, "file_path": "src/auth_response.py", "verbatim_snippet": quote,
            }],
        })

    def located_analysis(self, **location) -> LocatedGitHubExtraction:
        return LocatedGitHubExtraction.model_validate({
            "reason": "Cambia el contrato de respuesta.", "is_internal_noise": False, "verdict_location": None,
            "extracted_atoms": [{**self.technical_change, **location}],
        })

    async def test_quote_without_diff_markers_recovers_exact_lines_from_auth_patch(self):
        source_lines = self.patch.splitlines(keepends=True)
        without_markers = "".join(line[1:] for line in source_lines[2:4])
        gateway = SimpleNamespace(generate_json=AsyncMock(side_effect=[
            self.literal_analysis(without_markers), self.located_analysis(file_id="F1", start_line=3, end_line=4),
        ]))
        result = await extract_github_result(self.event, self.files, gateway)
        atom, = result.atoms
        self.assertEqual(atom["evidence"]["verbatim_snippet"], "".join(source_lines[2:4]))
        self.assertEqual(atom["evidence"]["context_snippet"], self.patch)
        initial, retry = gateway.generate_json.await_args_list
        self.assertEqual(initial.args, ("extractor", GitHubExtraction))
        self.assertEqual(retry.args, ("extractor", LocatedGitHubExtraction))
        self.assertTrue(initial.kwargs["prefer_strict"])
        self.assertTrue(retry.kwargs["prefer_strict"])
        file, = json.loads(retry.kwargs["user_prompt"])["files"]
        self.assertEqual((file["file_id"], file["lines"][2]["line"]), ("F1", 3))

    async def test_exact_quote_does_not_trigger_recovery(self):
        quote = self.patch.splitlines()[3]
        gateway = SimpleNamespace(generate_json=AsyncMock(return_value=self.literal_analysis(quote)))
        result = await extract_github_result(self.event, self.files, gateway)
        self.assertEqual(result.atoms[0]["evidence"]["verbatim_snippet"], quote)
        gateway.generate_json.assert_awaited_once()

    async def test_size_or_format_errors_split_files_and_keep_grounded_atoms(self):
        local_patch = "+.logo { margin: 0; }\n"
        files = [*self.files, {"filename": "src/local.css", "module_ids": ["auth-service"], "patch": local_patch}]
        local_noise = GitHubExtraction(
            reason="Ajuste visual local.", file_path="src/local.css", verbatim_snippet=local_patch,
            is_internal_noise=True, extracted_atoms=[],
        )
        quote = self.patch.splitlines()[3]
        for error in (ProviderRequestTooLarge("HTTP 413."), InvalidProviderOutput("JSON inválido.")):
            with self.subTest(error=type(error).__name__):
                gateway = SimpleNamespace(generate_json=AsyncMock(side_effect=[
                    error, self.literal_analysis(quote), local_noise,
                ]))
                result = await extract_github_result(self.event, files, gateway)
                atom, = result.atoms
                self.assertEqual(atom["evidence"]["verbatim_snippet"], quote)
                self.assertEqual(result.state, EventState.CROSSING)
                prompts = [json.loads(call.kwargs["user_prompt"])["files"]
                           for call in gateway.generate_json.await_args_list]
                self.assertEqual(prompts, [files, self.files, files[1:]])

    async def test_413_splits_one_file_at_a_hunk_boundary(self):
        last_hunk = '@@ -20 +20,2 @@ def response_headers(response):\n+    response.headers["X-Correlation-ID"] = ref\n     return response\n'
        full_patch = self.patch + last_hunk
        files = [{**self.files[0], "patch": full_patch}]
        quote = last_hunk.splitlines()[1]
        gateway = SimpleNamespace(generate_json=AsyncMock(side_effect=[
            ProviderRequestTooLarge("Too large."),
            self.literal_analysis(self.patch.splitlines()[2]), self.literal_analysis(quote),
        ]))
        result = await extract_github_result(self.event, files, gateway)
        self.assertEqual(len(result.atoms), 2)
        self.assertEqual(result.atoms[1]["evidence"]["verbatim_snippet"], quote)
        self.assertIn(self.patch.splitlines()[3], result.atoms[1]["evidence"]["context_snippet"])
        prompts = [json.loads(call.kwargs["user_prompt"])["files"][0]["patch"]
                   for call in gateway.generate_json.await_args_list]
        self.assertEqual(prompts, [full_patch, self.patch, last_hunk])

    def test_context_caps_long_lines_while_preserving_literal_quote(self):
        quote = '+    response.headers["X-Correlation-ID"] = ref'
        patch = "+" + "x" * 12000 + "\n" + quote + "\n"
        context = patch_context(patch, quote)
        self.assertIn(quote, context)
        self.assertIn(context, patch)
        self.assertLess(len(context), len(patch))

    async def test_retry_rejects_unknown_files_invalid_ranges_and_wrong_module(self):
        locations = (
            {"file_id": "F9", "start_line": 3, "end_line": 4},
            {"file_id": "F1", "start_line": 3, "end_line": 99},
            {"file_id": "F1", "start_line": 1, "end_line": 1},
            {"file_id": "F1", "start_line": 3, "end_line": 4, "primary_module_id": "payments-api"},
        )
        for location in locations:
            with self.subTest(location=location):
                gateway = SimpleNamespace(generate_json=AsyncMock(side_effect=[
                    self.literal_analysis("Evidencia inventada."), self.located_analysis(**location),
                ]))
                with self.assertRaisesRegex(ExtractionRejected, "GITHUB_NO_GROUNDED_ATOMS") as rejected:
                    await extract_github_result(self.event, self.files, gateway)
                self.assertIn("cita no literal 1", rejected.exception.detail)
                self.assertEqual(gateway.generate_json.await_count, 2)
