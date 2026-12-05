from pymongo.asynchronous.database import AsyncDatabase

from app.services.contract_evidence import named_contract_fields
from app.services.cross_findings import is_distinct_local_contract

VECTOR_INDEX_NAME = "idx_vector_knowledge"
VECTOR_CANDIDATES = 5
MAX_CANDIDATES = 8
ATOM_PROJECTION = {"embedding": 0}


def earlier_atoms(trigger: dict) -> dict:
    return {
        "$or": [
            {"occurred_at": {"$lt": trigger["occurred_at"]}},
            {"occurred_at": trigger["occurred_at"], "event_id": {"$lt": trigger["event_id"]}},
        ]
    }


def topical_modules(trigger: dict, topology: dict[str, list[str]]) -> set[str]:
    roots = {trigger["primary_module_id"], *trigger.get("related_module_ids", [])}
    upstream = {dependency for module_id in roots for dependency in topology.get(module_id, [])}
    downstream = {module_id for module_id, dependencies in topology.items() if roots.intersection(dependencies)}
    return roots | upstream | downstream


def vector_pipeline(trigger: dict) -> list[dict]:
    scope = {"project_id": trigger["project_id"], "lifecycle_status": "ACTIVE"}
    canonical_filter = {
        **scope, "simulation_run_id": trigger.get("simulation_run_id"),
        "event_id": {"$ne": trigger["event_id"]}, **earlier_atoms(trigger),
    }
    if model := trigger.get("embedding_model"):
        canonical_filter["$and"] = [{"$or": [{"embedding_model": model}, {"embedding_model": {"$exists": False}}]}]
    return [
        {"$vectorSearch": {
            "index": VECTOR_INDEX_NAME, "path": "embedding", "queryVector": trigger["embedding"],
            "filter": scope, "numCandidates": 400, "limit": 20,
        }},
        {"$match": canonical_filter},
        {"$limit": VECTOR_CANDIDATES},
        {"$project": ATOM_PROJECTION},
    ]


async def retrieve_candidates(database: AsyncDatabase, trigger: dict, topology: dict[str, list[str]]) -> list[dict]:
    atoms = database.knowledge_atoms
    async with await atoms.aggregate(vector_pipeline(trigger)) as cursor:
        semantic = await cursor.to_list()

    recent = {
        "project_id": trigger["project_id"], "lifecycle_status": "ACTIVE",
        "simulation_run_id": trigger.get("simulation_run_id"),
        "event_id": {"$ne": trigger["event_id"]},
        **earlier_atoms(trigger),
    }
    if not trigger.get("simulation_run_id"):
        recent["primary_module_id"] = {"$in": sorted(topical_modules(trigger, topology))}
    opposite_domain = "CONVERSATION" if trigger["origin_domain"] == "CODE" else "CODE"
    sort = [("occurred_at", -1), ("event_id", -1), ("_id", 1)]
    # Keep same-module agreements discoverable during Atlas index propagation and concurrent commits.
    same_module_agreements = {
        **recent, "origin_domain": "CONVERSATION", "primary_module_id": trigger["primary_module_id"],
        "atom_kind": {"$in": ["DECISION", "CONSTRAINT"]},
    }
    agreements = await atoms.find(same_module_agreements, ATOM_PROJECTION, sort=sort, limit=3).to_list()
    nearby = await atoms.find(recent, ATOM_PROJECTION, sort=sort, limit=8).to_list()
    nearby.sort(key=lambda atom: atom["origin_domain"] != opposite_domain)
    neighbors = [atom for atom in nearby if atom["primary_module_id"] != trigger["primary_module_id"]]

    combined: dict[str, dict] = {}
    for candidate in [*agreements[:2], *semantic, *neighbors, *agreements[2:], *nearby]:
        if candidate.get("evidence", {}).get("verbatim_snippet") and not is_distinct_local_contract(trigger, candidate):
            combined.setdefault(candidate["_id"], candidate)
    trigger_fields = named_contract_fields(trigger)
    ranked = sorted(combined.values(), key=lambda candidate: not trigger_fields.intersection(named_contract_fields(candidate)))
    return ranked[:MAX_CANDIDATES]
