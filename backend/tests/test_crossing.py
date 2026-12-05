import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bson import ObjectId
from pydantic import ValidationError

from app.agents.forensic import judge_agreement_replacements, judge_candidates
from app.models.crossing import AgreementReview, ForensicAnalysis, TechnicalAnalysis
from app.services.contract_evidence import named_contract_fields
from app.services.cross_candidates import topical_modules, vector_pipeline
from app.services.cross_findings import CrossResults, accumulate_findings, is_distinct_local_contract, split_agreement_candidates
from app.services.impacts import persist_impact
from scripts.seed_corepay import COREPAY

TOPOLOGY = {module.module_id: module.depends_on_module_ids for module in COREPAY.modules}


def atom(atom_id: str, domain: str, quote: str, *, module: str = "payments-api", authors=None) -> dict:
    return {
        "_id": atom_id, "event_id": ObjectId(), "project_id": "corepay", "origin_domain": domain,
        "atom_kind": "DECISION" if domain == "CONVERSATION" else "TECHNICAL_CHANGE",
        "primary_module_id": module, "canonical_statement": quote, "related_module_ids": [],
        "actor_member_ids": authors or [], "evidence": {"ref_id": atom_id, "verbatim_snippet": quote},
        "occurred_at": datetime.now(timezone.utc), "embedding": [0.1] * 1024,
    }


def analysis(candidate: dict, verdict: str, confidence=0.65, candidate_id=None) -> ForensicAnalysis:
    return ForensicAnalysis.model_validate({"findings": [{
        "reason": "Comparación de la misma regla con respaldo literal.",
        "candidate_id": candidate_id or candidate["_id"],
        "verdict": verdict, "severity": "WARNING", "confidence_score": confidence,
        "actionable_recommendation": "Revisar el contrato antes de publicar.",
    }]})


class ForensicTests(unittest.TestCase):
    def test_same_module_drift_matches_the_public_field_and_preserves_the_agreement_reference(self):
        current = atom("current-agreement", "CONVERSATION", "El campo payment_reference debe devolver HTTP 422 si falta.")
        previous = atom("older-agreement", "CONVERSATION", "El campo billing_reference debe devolver HTTP 422 si falta.")
        change = atom("commit", "CODE", 'if request.body.get("payment_reference") is None:\n+    return Response(200)')
        self.assertEqual(named_contract_fields(change), {"payment_reference"})
        self.assertTrue(is_distinct_local_contract(change, previous))
        self.assertFalse(is_distinct_local_contract(change, current))

        results = CrossResults()
        for candidate in (previous, current):
            accumulate_findings(results, change, [candidate], analysis(candidate, "SPEC_CODE_DRIFT"), TOPOLOGY, COREPAY)
        impact, = results.impacts.values()
        self.assertEqual(impact["agreement_ref_id"], "current-agreement")
        self.assertEqual(results.discarded, {"DIFFERENT_CONTRACT_FIELDS": 1})

    def test_replacement_does_not_supersede_a_different_explicit_field(self):
        replacement = atom("new", "CONVERSATION", "Se revoca la regla del campo `payment_reference`.")
        older = atom("old", "CONVERSATION", "El campo `billing_reference` es obligatorio.")
        results = CrossResults()
        accumulate_findings(results, replacement, [older], analysis(older, "SUPERSEDES_PREVIOUS_AGREEMENT"), TOPOLOGY, COREPAY)
        self.assertEqual(results.superseded, {})
        self.assertEqual(results.discarded, {"DIFFERENT_CONTRACT_FIELDS": 1})

    def test_retrieval_uses_first_stage_and_includes_reverse_neighbors(self):
        trigger = atom("one", "CODE", "patch")
        pipeline = vector_pipeline(trigger)
        self.assertEqual(next(iter(pipeline[0])), "$vectorSearch")
        self.assertEqual(pipeline[0]["$vectorSearch"]["filter"], {"project_id": "corepay", "lifecycle_status": "ACTIVE"})
        self.assertEqual(pipeline[1]["$match"]["event_id"], {"$ne": trigger["event_id"]})
        self.assertEqual(pipeline[2], {"$limit": 5})
        self.assertEqual(topical_modules(trigger, TOPOLOGY), {"payments-api", "billing-webhooks", "mobile-checkout"})

    def test_distinct_commits_anchor_the_same_conflict_and_filter_weak_or_unknown_findings(self):
        agreed = atom("agreement", "CONVERSATION", "El campo será obligatorio.")
        first = atom("commit-one", "CODE", "+return optional")
        second = atom("commit-two", "CODE", "+return optional")
        signatures = []
        for change in (first, second):
            results = CrossResults()
            for rejected in (
                analysis(agreed, "SPEC_CODE_DRIFT", confidence=0.64),
                analysis(agreed, "SPEC_CODE_DRIFT", candidate_id="unknown"),
            ):
                accumulate_findings(results, change, [agreed], rejected, TOPOLOGY, COREPAY)
            self.assertEqual(results.impacts, {})
            self.assertEqual(results.discarded, {"LOW_CONFIDENCE": 1, "UNKNOWN_CANDIDATE": 1})
            accumulate_findings(results, change, [agreed], analysis(agreed, "SPEC_CODE_DRIFT"), TOPOLOGY, COREPAY)
            proposal, = results.impacts.values()
            signatures.append(proposal["dedup_signature"])
            self.assertEqual(proposal["affected_side"]["owner_member_id"], "carlos")
            self.assertEqual(proposal["evidence_timeline"][0]["event_id"], change["event_id"])
        self.assertEqual(*signatures)

    def test_supersession_requires_agreements_of_the_same_module(self):
        prior = atom("prior", "CONVERSATION", "Obligatorio")
        replacement = atom("replacement", "CONVERSATION", "Ahora será opcional")
        unrelated = atom("other", "CONVERSATION", "Opcional", module="auth-service")
        results = CrossResults()
        for candidate in (prior, unrelated):
            outcome = analysis(candidate, "SUPERSEDES_PREVIOUS_AGREEMENT")
            accumulate_findings(results, replacement, [candidate], outcome, TOPOLOGY, COREPAY)
        self.assertEqual(results.superseded, {"prior": "replacement"})
        self.assertEqual(results.impacts, {})

    def test_replacement_review_receives_only_prior_agreements_from_the_same_module(self):
        replacement = atom("replacement", "CONVERSATION", "Ahora será opcional")
        prior = atom("prior", "CONVERSATION", "Obligatorio")
        code = atom("commit", "CODE", "Implementación")
        unrelated = atom("other", "CONVERSATION", "Otro acuerdo", module="auth-service")
        agreements, other_candidates = split_agreement_candidates(replacement, [code, prior, unrelated])
        self.assertEqual(agreements, [prior])
        self.assertEqual(other_candidates, [code, unrelated])
        self.assertEqual(split_agreement_candidates(code, [prior]), ([], [prior]))

    def test_cascade_targets_consumer_and_duplicate_work_requires_distinct_authors(self):
        upstream = atom("upstream", "CODE", "Contrato nuevo", authors=["carlos"])
        downstream = atom("downstream", "CODE", "Consumo contrato", module="mobile-checkout", authors=["sofia"])
        revision = atom("revision", "CODE", "Mismo autor", module="auth-service", authors=["carlos"])
        results = CrossResults()
        for verdict, candidate in (("CASCADING_IMPACT", downstream), ("DUPLICATE_WORK", downstream), ("DUPLICATE_WORK", revision)):
            accumulate_findings(results, upstream, [candidate], analysis(candidate, verdict), TOPOLOGY, COREPAY)
        self.assertEqual(len(results.impacts), 2)
        by_type = {item["impact_category"]: item["target_module_id"] for item in results.impacts.values()}
        self.assertEqual(by_type, {"CASCADING_IMPACT": "mobile-checkout", "DUPLICATE_WORK": "payments-api"})

    def test_aligned_requires_code_and_a_matching_agreement_in_mixed_analysis(self):
        change = atom("auth-change", "CODE", "Se propaga el encabezado.", module="auth-service", authors=["diego"])
        peer = atom("payment-change", "CODE", "Se propaga el encabezado.", authors=["carlos"])
        agreed = atom("auth-agreement", "CONVERSATION", "Se aprobó propagar el encabezado.", module="auth-service")
        results = CrossResults()
        for candidate in (peer, agreed):
            accumulate_findings(results, change, [candidate], analysis(candidate, "ALIGNED_NO_ISSUE"), TOPOLOGY, COREPAY)
        self.assertEqual(results.returned_verdicts, {"ALIGNED_NO_ISSUE": 2})
        self.assertEqual(results.discarded, {"INVALID_ALIGNMENT_PAIR": 1})
        self.assertEqual(results.verdict_counts, {"ALIGNED_NO_ISSUE": 1})
        self.assertEqual(results.impacts, {})


class ImpactPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_replacement_judge_keeps_revocation_context_and_returns_supersession(self):
        replacement = atom("replacement", "CONVERSATION", "Desde ahora es opcional.")
        prior = atom("prior", "CONVERSATION", "Antes era obligatorio.")
        gateway = SimpleNamespace(generate_json=AsyncMock(return_value=AgreementReview.model_validate({
            "replacements": [{"reason": "Se revocó la regla anterior.", "candidate_id": "C1", "confidence_score": 0.95}],
        })))
        result = await judge_agreement_replacements(
            gateway, replacement, [prior], "La regla anterior queda revocada. Desde ahora es opcional.",
        )
        request = gateway.generate_json.await_args.kwargs["user_prompt"]
        self.assertIn("La regla anterior queda revocada.", request)
        self.assertEqual(result.findings[0].candidate_id, "prior")
        self.assertEqual(result.findings[0].verdict, "SUPERSEDES_PREVIOUS_AGREEMENT")

    async def test_judge_resolves_short_references_to_supplied_atoms(self):
        trigger = atom("sha-trigger", "CODE", "+ nueva regla")
        agreement = atom("sha-agreement", "CONVERSATION", "Regla acordada")
        response = analysis(agreement, "SPEC_CODE_DRIFT", candidate_id="C1")
        gateway = SimpleNamespace(generate_json=AsyncMock(return_value=response))
        result = await judge_candidates(gateway, trigger, [agreement], TOPOLOGY)
        request = gateway.generate_json.await_args.kwargs["user_prompt"]
        self.assertIn('"id": "C1"', request)
        self.assertNotIn("sha-agreement", request)
        self.assertEqual(result.findings[0].candidate_id, "sha-agreement")

    async def test_code_only_judge_can_report_duplicate_but_schema_rejects_alignment(self):
        earlier = atom("payments-change", "CODE", "Propaga X-Correlation-ID a la respuesta.", authors=["carlos"])
        later = atom("auth-change", "CODE", "Copies X-Correlation-ID into the response.", module="auth-service", authors=["diego"])
        alignment = analysis(earlier, "ALIGNED_NO_ISSUE", candidate_id="C1")
        with self.assertRaises(ValidationError):
            TechnicalAnalysis.model_validate(alignment.model_dump())

        duplicate = analysis(earlier, "DUPLICATE_WORK", candidate_id="C1")
        gateway = SimpleNamespace(generate_json=AsyncMock(return_value=TechnicalAnalysis.model_validate(duplicate.model_dump())))
        result = await judge_candidates(gateway, later, [earlier], TOPOLOGY)
        self.assertEqual(gateway.generate_json.await_args.args, ("judge", TechnicalAnalysis))
        results = CrossResults()
        accumulate_findings(results, later, [earlier], result, TOPOLOGY, COREPAY)
        impact, = results.impacts.values()
        self.assertEqual(impact["impact_category"], "DUPLICATE_WORK")
        self.assertEqual(impact["affected_side"]["owner_member_id"], "diego")

    async def test_active_impact_uses_event_guard_for_count_and_evidence(self):
        collection = SimpleNamespace(find_one=AsyncMock(side_effect=[None, {"_id": "existing"}]), update_one=AsyncMock())
        trigger = atom("commit", "CODE", "optional")
        agreement = atom("agreement", "CONVERSATION", "mandatory")
        results = CrossResults()
        accumulate_findings(results, trigger, [agreement], analysis(agreement, "SPEC_CODE_DRIFT"), TOPOLOGY, COREPAY)
        impact, = results.impacts.values()
        await persist_impact(SimpleNamespace(dependency_impacts=collection), impact, None)
        selector, update = collection.update_one.await_args.args
        self.assertEqual(selector, {"_id": "existing", "evidence_timeline.event_id": {"$ne": trigger["event_id"]}})
        self.assertEqual(update["$inc"], {"occurrence_count": 1})
        self.assertEqual(update["$push"], {"evidence_timeline": impact["evidence_timeline"][0]})
