import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256

from app.models.extraction import CodeAtom, ConversationExtraction, GitHubExtraction, LocatedGitHubExtraction, PatchLocation
from app.models.ingest import EventState
from app.models.topology import ProjectTopology
from app.services.preprocessing import resolve_modules

MAX_PATCH_CONTEXT_CHARS = 6000


class ExtractionRejected(RuntimeError):
    """A stable error code describing an event that cannot be extracted."""

    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(code)
        self.detail = detail


@dataclass(slots=True)
class ExtractionResult:
    atoms: list[dict] = field(default_factory=list)
    impacts: list[dict] = field(default_factory=list)
    audit: dict | None = None
    state: EventState = EventState.CROSSING


def digest(*values: str) -> str:
    return sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def literal_quote(snippet: str, source: str) -> bool:
    return bool(snippet.strip()) and snippet in source


def occurred_at(event: dict) -> datetime:
    supplied = event["payload"].get("occurred_at")
    if supplied:
        return datetime.fromisoformat(supplied)
    return event["received_at"].replace(tzinfo=timezone.utc)


def evidence(event: dict, snippet: str) -> dict:
    return {
        "ref_id": event["payload"]["external_ref"],
        "external_url": event["payload"].get("external_url"),
        "verbatim_snippet": snippet,
    }


def knowledge_atom(
    event: dict, origin: str, kind: str, module_id: str, canonical: str, snippet: str,
    related: list[str] | None = None, filename: str | None = None,
) -> dict:
    reference = evidence(event, snippet)
    if filename:
        reference["filename"] = filename
    return {
        "_id": digest(str(event["_id"]), origin, kind, module_id, canonical, snippet, filename or ""),
        "event_id": event["_id"],
        "project_id": event["project_id"],
        **({"simulation_run_id": event["simulation_run_id"]} if "simulation_run_id" in event else {}),
        "origin_domain": origin,
        "atom_kind": kind,
        "primary_module_id": module_id,
        "related_module_ids": related or [],
        "canonical_statement": canonical,
        "evidence": reference,
        "lifecycle_status": "ACTIVE",
        "occurred_at": occurred_at(event),
        "actor_member_ids": event.get("normalized", {}).get("member_ids", []) if origin == "CODE" else [],
        "branch": event["payload"].get("branch") if origin == "CODE" else None,
    }


def conversation_result(
    event: dict, topology: ProjectTopology, extraction: ConversationExtraction
) -> ExtractionResult:
    payload = event["payload"]
    text = payload["text"]
    attendees = event["normalized"]["member_ids"]
    modules = {module.module_id: module for module in topology.modules}
    members = {member.member_id: member for member in topology.members}
    smells = {
        (smell.kind, smell.verbatim_snippet): smell.model_dump()
        for smell in extraction.governance_smells if literal_quote(smell.verbatim_snippet, text)
    }

    result = ExtractionResult()
    decisions: dict[str, str] = {}
    extracted_decisions: set[tuple[str, str]] = set()
    for atom in extraction.extracted_atoms:
        module_id = atom.primary_module_id
        if module_id not in modules or not literal_quote(atom.verbatim_snippet, text):
            continue
        related = sorted({item for item in atom.related_module_ids if item in modules and item != module_id})
        result.atoms.append(knowledge_atom(
            event, "CONVERSATION", atom.atom_kind, module_id, atom.canonical_statement, atom.verbatim_snippet, related,
        ))
        if atom.atom_kind == "DECISION":
            decisions.setdefault(module_id, atom.verbatim_snippet)
            extracted_decisions.add((module_id, atom.verbatim_snippet))

    for decision in extraction.module_decisions:
        module_id = decision.module_id
        snippet = decision.verbatim_snippet
        if module_id not in modules or not literal_quote(snippet, text):
            continue
        decisions.setdefault(module_id, snippet)
        if (module_id, snippet) not in extracted_decisions:
            result.atoms.append(knowledge_atom(event, "CONVERSATION", "DECISION", module_id, decision.canonical_statement, snippet))
            extracted_decisions.add((module_id, snippet))

    absent: dict[str, dict] = {}
    for module_id, snippet in sorted(decisions.items()):
        owner_id = modules[module_id].owner_member_id
        if not attendees or owner_id in attendees or owner_id not in members:
            continue
        owner = members[owner_id]
        stakeholder = absent.setdefault(owner_id, {"member_id": owner_id, "name": owner.display_name, "module_ids": []})
        stakeholder["module_ids"].append(module_id)
        result.impacts.append(governance_impact(event, module_id, owner_id, owner.display_name, snippet))

    result.audit = {
        "_id": event["_id"],
        "event_id": event["_id"],
        "project_id": event["project_id"],
        "source": payload["source"],
        "title": payload.get("title"),
        "occurred_at": occurred_at(event),
        "executive_summary": extraction.executive_summary,
        "attendees": attendees,
        "missing_stakeholders": list(absent.values()),
        "governance_smells": list(smells.values()),
        "clarity_score": max(0, 100 - 15 * len(smells) - 20 * len(absent)),
    }
    return result


def governance_impact(event: dict, module_id: str, owner_id: str, owner_name: str, snippet: str) -> dict:
    reference = evidence(event, snippet)
    origin_ref = f"{event['payload']['source']}:{reference['ref_id']}"
    timestamp = occurred_at(event)
    return {
        "_id": digest(str(event["_id"]), module_id, "GOVERNANCE_GAP"),
        "event_id": event["_id"],
        "project_id": event["project_id"],
        **({"simulation_run_id": event["simulation_run_id"]} if "simulation_run_id" in event else {}),
        "dedup_signature": digest(origin_ref, module_id, "GOVERNANCE_GAP"),
        "impact_category": "GOVERNANCE_GAP",
        "severity": "CRITICAL_BLOCKER",
        "confidence_score": 1.0,
        "resolution_state": "OPEN",
        "origin_side": {"origin_domain": "CONVERSATION", **reference},
        "affected_side": {"module_id": module_id, "owner_member_id": owner_id, "owner_name": owner_name},
        "occurrence_count": 1,
        "evidence_timeline": [{"event_id": event["_id"], "occurred_at": timestamp, **reference}],
        "occurred_at": timestamp,
        "actionable_recommendation": f"Confirma con {owner_name} la decisión sobre {module_id}.",
    }


def github_inputs(event: dict, topology: ProjectTopology) -> list[dict]:
    payload = event["payload"]
    inputs = []
    for file in payload["files"]:
        files = [name for name in (file["filename"], file.get("previous_filename")) if name]
        module_ids = resolve_modules(topology, payload["repo_full_name"], files)
        if module_ids and file.get("patch"):
            inputs.append({"filename": file["filename"], "patch": file["patch"], "module_ids": module_ids})
    return inputs


def patch_context(patch: str, snippet: str) -> str:
    """Keep complete nearby lines, including removal and addition markers."""
    offset = patch.index(snippet)
    first = patch.count("\n", 0, offset)
    last = patch.count("\n", 0, offset + len(snippet.rstrip("\r\n")))
    lines = patch.splitlines(keepends=True)
    context_start = max(first - 4, 0)
    context = "".join(lines[context_start:last + 5])
    budget = max(MAX_PATCH_CONTEXT_CHARS, len(snippet))
    if len(context) <= budget:
        return context
    quote_start = offset - sum(len(line) for line in lines[:context_start])
    start = max(0, quote_start - (budget - len(snippet)) // 2)
    return context[start:start + budget]


def citable_evidence(atom: dict) -> str:
    reference = atom.get("evidence", {})
    return reference.get("context_snippet") or reference.get("verbatim_snippet", "")


def patch_location(indexed_files: dict[str, dict], location: PatchLocation) -> tuple[str, str] | None:
    file = indexed_files.get(location.file_id)
    if not file:
        return None
    lines = file["patch"].splitlines(keepends=True)
    start, end = location.start_line, location.end_line
    if not (1 <= start <= end <= len(lines) and end - start < 12):
        return None
    selected = lines[start - 1:end]
    if not any(line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- ")) for line in selected):
        return None
    return file["filename"], "".join(selected)


def github_extraction_from_locations(
    indexed_files: dict[str, dict], extraction: LocatedGitHubExtraction,
) -> GitHubExtraction:
    if extraction.verdict_location is not None:
        verdict = patch_location(indexed_files, extraction.verdict_location)
        if verdict is None:
            raise ExtractionRejected("GITHUB_UNGROUNDED_VERDICT", "El rango de evidencia del veredicto no pertenece a un cambio.")
        file_path, snippet = verdict
        return GitHubExtraction(
            reason=extraction.reason, file_path=file_path, verbatim_snippet=snippet,
            is_internal_noise=True, extracted_atoms=[],
        )

    atoms = []
    for atom in extraction.extracted_atoms:
        located = patch_location(indexed_files, atom)
        if located:
            file_path, snippet = located
            atoms.append(CodeAtom(
                reason=atom.reason, file_path=file_path, verbatim_snippet=snippet,
                primary_module_id=atom.primary_module_id, canonical_statement=atom.canonical_statement,
            ))
    if not atoms:
        raise ExtractionRejected("GITHUB_NO_GROUNDED_ATOMS", "El reintento no seleccionó un rango válido de un archivo conocido.")
    return GitHubExtraction(
        reason=extraction.reason, file_path=atoms[0].file_path, verbatim_snippet=atoms[0].verbatim_snippet,
        is_internal_noise=False, extracted_atoms=atoms,
    )


def github_result(
    event: dict, files: list[dict], extraction: GitHubExtraction, *, source_patches: dict[str, str] | None = None,
) -> ExtractionResult:
    by_name = {file["filename"]: file for file in files}
    patches = source_patches if source_patches is not None else {name: file["patch"] for name, file in by_name.items()}
    if extraction.is_internal_noise:
        evidence_file = by_name.get(extraction.file_path)
        if not evidence_file or not literal_quote(extraction.verbatim_snippet, evidence_file["patch"]):
            raise ExtractionRejected("GITHUB_UNGROUNDED_VERDICT", "El veredicto no citó literalmente un archivo conocido.")
        return ExtractionResult(state=EventState.IGNORED_NOISE)

    atoms = []
    unknown_file = wrong_module = invalid_quote = 0
    for atom in extraction.extracted_atoms:
        file = by_name.get(atom.file_path)
        if file is None:
            unknown_file += 1
            continue
        if atom.primary_module_id not in file["module_ids"]:
            wrong_module += 1
            continue
        if not literal_quote(atom.verbatim_snippet, file["patch"]):
            invalid_quote += 1
            continue
        record = knowledge_atom(
            event, "CODE", "TECHNICAL_CHANGE", atom.primary_module_id, atom.canonical_statement,
            atom.verbatim_snippet, filename=atom.file_path,
        )
        record["evidence"]["context_snippet"] = patch_context(patches[atom.file_path], atom.verbatim_snippet)
        atoms.append(record)
    if not atoms:
        raise ExtractionRejected(
            "GITHUB_NO_GROUNDED_ATOMS",
            f"Átomos descartados por archivo desconocido {unknown_file}, módulo inválido {wrong_module}, cita no literal {invalid_quote}.",
        )
    return ExtractionResult(atoms=atoms)
