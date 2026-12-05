from collections import Counter
from dataclasses import dataclass, field

from app.models.crossing import ForensicAnalysis, ForensicFinding
from app.models.topology import ProjectTopology
from app.services.contract_evidence import different_explicit_fields
from app.services.extraction_results import citable_evidence, digest

MIN_CONFIDENCE = 0.65
AGREEMENT_KINDS = {"DECISION", "CONSTRAINT"}


@dataclass(slots=True)
class CrossResults:
    impacts: dict[str, dict] = field(default_factory=dict)
    superseded: dict[str, str] = field(default_factory=dict)
    verdict_counts: Counter[str] = field(default_factory=Counter)
    returned_verdicts: Counter[str] = field(default_factory=Counter)
    discarded: Counter[str] = field(default_factory=Counter)
    candidate_pairs: int = 0
    replacement_candidate_pairs: int = 0
    agreement_event_ids: set[str] = field(default_factory=set)


def is_agreement(atom: dict) -> bool:
    return atom["origin_domain"] == "CONVERSATION" and atom["atom_kind"] in AGREEMENT_KINDS


def is_distinct_local_contract(trigger: dict, candidate: dict) -> bool:
    if trigger["primary_module_id"] != candidate["primary_module_id"]:
        return False
    if is_agreement(trigger) and (is_agreement(candidate) or candidate["origin_domain"] == "CODE"):
        return different_explicit_fields(trigger, candidate)
    return is_agreement(candidate) and trigger["origin_domain"] == "CODE" and different_explicit_fields(trigger, candidate)


def split_agreement_candidates(trigger: dict, candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    if not is_agreement(trigger):
        return [], candidates
    previous_agreements = [
        atom for atom in candidates
        if is_agreement(atom) and atom["primary_module_id"] == trigger["primary_module_id"]
    ]
    agreement_ids = {atom["_id"] for atom in previous_agreements}
    return previous_agreements, [atom for atom in candidates if atom["_id"] not in agreement_ids]


def affected_module(finding: ForensicFinding, trigger: dict, candidate: dict, topology: dict[str, list[str]]) -> str | None:
    origin_module = trigger["primary_module_id"]
    candidate_module = candidate["primary_module_id"]
    if finding.verdict in {"SPEC_CODE_DRIFT", "ALIGNED_NO_ISSUE"}:
        for agreement, code in ((trigger, candidate), (candidate, trigger)):
            if is_agreement(agreement) and code["origin_domain"] == "CODE" and (
                code["primary_module_id"] == agreement["primary_module_id"]
                or code["primary_module_id"] in agreement.get("related_module_ids", [])
            ):
                return code["primary_module_id"]
    elif finding.verdict == "CASCADING_IMPACT":
        depends_on = set(topology.get(candidate_module, [])) | set(candidate.get("related_module_ids", []))
        if origin_module != candidate_module and origin_module in depends_on:
            return candidate_module
    elif finding.verdict == "DUPLICATE_WORK" and trigger["origin_domain"] == candidate["origin_domain"] == "CODE":
        trigger_authors = set(trigger.get("actor_member_ids", []))
        candidate_authors = set(candidate.get("actor_member_ids", []))
        distinct_branches = (
            bool(trigger.get("branch") and candidate.get("branch")) and trigger["branch"] != candidate["branch"]
        )
        if trigger_authors and candidate_authors and trigger_authors.isdisjoint(candidate_authors) and (
            origin_module != candidate_module or distinct_branches
        ):
            return origin_module
    return None


def evidence_side(atom: dict) -> dict:
    return {
        "atom_id": atom["_id"], "module_id": atom["primary_module_id"], "origin_domain": atom["origin_domain"],
        "canonical_statement": atom["canonical_statement"],
        **atom["evidence"], "verbatim_snippet": citable_evidence(atom),
    }


def accumulate_findings(
    results: CrossResults, trigger: dict, candidates: list[dict], analysis: ForensicAnalysis,
    topology: dict[str, list[str]], project: ProjectTopology,
) -> None:
    by_id = {atom["_id"]: atom for atom in candidates}
    modules = {module.module_id: module for module in project.modules}
    owners = {member.member_id: member.display_name for member in project.members}
    seen: set[tuple[str, str]] = set()
    results.candidate_pairs += len(candidates)
    results.agreement_event_ids.update(str(atom["event_id"]) for atom in candidates if is_agreement(atom))
    for finding in analysis.findings:
        results.returned_verdicts[finding.verdict] += 1
        candidate = by_id.get(finding.candidate_id)
        if candidate is None:
            results.discarded["UNKNOWN_CANDIDATE"] += 1
            continue
        if finding.confidence_score < MIN_CONFIDENCE:
            results.discarded["LOW_CONFIDENCE"] += 1
            continue
        if not citable_evidence(trigger).strip() or not citable_evidence(candidate).strip():
            results.discarded["MISSING_EVIDENCE"] += 1
            continue
        pair = (finding.candidate_id, finding.verdict)
        if pair in seen:
            continue
        seen.add(pair)

        if finding.verdict == "ALIGNED_NO_ISSUE" and affected_module(finding, trigger, candidate, topology) is None:
            results.discarded["INVALID_ALIGNMENT_PAIR"] += 1
            continue
        if (
            finding.verdict in {"SPEC_CODE_DRIFT", "ALIGNED_NO_ISSUE", "SUPERSEDES_PREVIOUS_AGREEMENT"}
            and different_explicit_fields(trigger, candidate)
        ):
            results.discarded["DIFFERENT_CONTRACT_FIELDS"] += 1
            continue

        if finding.verdict in {"ALIGNED_NO_ISSUE", "UNRELATED"}:
            results.verdict_counts[finding.verdict] += 1
            continue
        if finding.verdict == "SUPERSEDES_PREVIOUS_AGREEMENT":
            if is_agreement(trigger) and is_agreement(candidate) and trigger["primary_module_id"] == candidate["primary_module_id"]:
                results.superseded.setdefault(candidate["_id"], trigger["_id"])
                results.verdict_counts[finding.verdict] += 1
            else:
                results.discarded["INVALID_REPLACEMENT"] += 1
            continue

        target = affected_module(finding, trigger, candidate, topology)
        if target not in modules:
            results.discarded["INVALID_IMPACT_PAIR"] += 1
            continue
        if not finding.severity or not finding.actionable_recommendation:
            results.discarded["INCOMPLETE_IMPACT"] += 1
            continue
        owner_id = modules[target].owner_member_id
        anchor = trigger if finding.verdict == "SPEC_CODE_DRIFT" and is_agreement(trigger) else candidate
        anchor_ref = f"{anchor['origin_domain']}:{anchor['primary_module_id']}:{anchor['evidence']['ref_id']}"
        signature = digest(anchor_ref, target, finding.verdict)
        origin_side = evidence_side(trigger)
        affected_side = {
            **evidence_side(candidate),
            "affected_module_id": target, "owner_member_id": owner_id, "owner_name": owners.get(owner_id),
        }
        observed_at = trigger["occurred_at"]
        entry = {
            "event_id": trigger["event_id"], "occurred_at": observed_at,
            "origin_side": origin_side, "affected_side": affected_side,
        }
        proposal = {
            "_id": digest(trigger["project_id"], signature, str(trigger["event_id"])),
            "event_id": trigger["event_id"], "project_id": trigger["project_id"], "dedup_signature": signature,
            **({"simulation_run_id": trigger["simulation_run_id"]} if "simulation_run_id" in trigger else {}),
            "target_module_id": target,
            "impact_category": finding.verdict, "severity": finding.severity, "confidence_score": finding.confidence_score,
            "resolution_state": "OPEN", "occurrence_count": 1, "occurred_at": observed_at,
            "latest_evidence_at": observed_at, "origin_side": origin_side, "affected_side": affected_side,
            "evidence_timeline": [entry], "actionable_recommendation": finding.actionable_recommendation,
        }
        if finding.verdict == "SPEC_CODE_DRIFT":
            proposal["agreement_ref_id"] = anchor["evidence"]["ref_id"]
        previous = results.impacts.get(signature)
        if previous is None or finding.confidence_score > previous["confidence_score"]:
            results.impacts[signature] = proposal
        results.verdict_counts[finding.verdict] += 1
