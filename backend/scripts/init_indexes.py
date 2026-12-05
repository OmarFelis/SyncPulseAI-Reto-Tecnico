"""Provision the MongoDB indexes defined in the SyncPulse AI architecture."""

import argparse
import asyncio
import os
import sys
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient, IndexModel
from pymongo.errors import DuplicateKeyError, OperationFailure, PyMongoError
from pymongo.operations import SearchIndexModel

BTREE_INDEXES = {
    "projects_topology": [IndexModel("slug", name="uq_project_slug", unique=True)],
    "raw_events": [
        IndexModel(
            [("project_id", ASCENDING), ("idempotency_key", ASCENDING)],
            name="uq_project_event_key",
            unique=True,
        )
    ],
    "meeting_audits": [
        IndexModel(
            [("project_id", ASCENDING), ("occurred_at", DESCENDING)],
            name="ix_project_meeting_date",
        )
    ],
    "dependency_impacts": [
        IndexModel(
            [("project_id", ASCENDING), ("dedup_signature", ASCENDING)],
            name="uq_project_active_impact_signature",
            unique=True,
            partialFilterExpression={"resolution_state": {"$in": ["OPEN", "ACKNOWLEDGED"]}},
        )
    ],
    "notifications": [
        IndexModel(
            [
                ("project_id", ASCENDING),
                ("recipient_member_id", ASCENDING),
                ("is_read", ASCENDING),
                ("created_at", DESCENDING),
            ],
            name="ix_project_recipient_unread_date",
        )
    ],
}

VECTOR_INDEX_NAME = "idx_vector_knowledge"
VECTOR_DIMENSIONS = 1024
VECTOR_FIELDS = [
    {
        "type": "vector",
        "path": "embedding",
        "numDimensions": VECTOR_DIMENSIONS,
        "similarity": "cosine",
    },
    {"type": "filter", "path": "project_id"},
    {"type": "filter", "path": "lifecycle_status"},
    {"type": "filter", "path": "origin_domain"},
    {"type": "filter", "path": "primary_module_id"},
]


async def create_btree_indexes(database):
    for collection, indexes in BTREE_INDEXES.items():
        await database[collection].create_indexes(indexes)


async def get_vector_index(collection):
    async with await collection.list_search_indexes(name=VECTOR_INDEX_NAME) as cursor:
        return await anext(cursor, None)


async def create_vector_index(database):
    collection = database["knowledge_atoms"]
    try:
        await database.create_collection(collection.name, check_exists=False)
    except OperationFailure as error:
        if error.code != 48:  # NamespaceExists
            raise

    if await get_vector_index(collection) is None:
        await collection.create_search_index(
            SearchIndexModel(
                name=VECTOR_INDEX_NAME,
                type="vectorSearch",
                definition={"fields": VECTOR_FIELDS},
            )
        )
    return collection


async def wait_for_vector_index(collection, timeout_seconds):
    try:
        async with asyncio.timeout(timeout_seconds):
            while True:
                index = await get_vector_index(collection)
                if index and index.get("status") in {"FAILED", "STALE"}:
                    raise RuntimeError(f"{VECTOR_INDEX_NAME} tiene estado {index['status']} en Atlas.")
                if index and index.get("status") == "READY" and index.get("queryable"):
                    fields = {
                        field["path"]: field
                        for field in index.get("latestDefinition", {}).get("fields", [])
                    }
                    mismatch = f"La definición de {VECTOR_INDEX_NAME} en Atlas difiere del plan."
                    if index.get("type") != "vectorSearch":
                        raise RuntimeError(mismatch)
                    for expected in VECTOR_FIELDS:
                        actual = fields.get(expected["path"], {})
                        if any(actual.get(key) != value for key, value in expected.items()):
                            raise RuntimeError(mismatch)
                    return
                await asyncio.sleep(3)
    except TimeoutError as error:
        raise RuntimeError(f"{VECTOR_INDEX_NAME} no llegó a READY en {timeout_seconds} s.") from error


async def verify_raw_event_uniqueness(collection):
    probe_id = uuid4().hex
    event = {"project_id": f"__index_check_{probe_id}", "idempotency_key": probe_id}
    await collection.insert_one(event.copy())
    try:
        await collection.insert_one(event.copy())
    except DuplicateKeyError:
        return
    else:
        raise RuntimeError("MongoDB aceptó dos eventos con la misma clave de idempotencia.")
    finally:
        await collection.delete_many(event)


async def provision(uri, database_name, verify, timeout_seconds):
    async with AsyncMongoClient(uri, serverSelectionTimeoutMS=5000) as client:
        database = client[database_name]
        await create_btree_indexes(database)
        print("Índices B-Tree aplicados.")
        collection = await create_vector_index(database)
        print(f"Índice vectorial {VECTOR_INDEX_NAME} solicitado o existente.")
        if verify:
            await verify_raw_event_uniqueness(database.raw_events)
            print("MongoDB rechazó el evento duplicado.")
            await wait_for_vector_index(collection, timeout_seconds)
            print(f"{VECTOR_INDEX_NAME} está READY y coincide con el plan.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Comprueba duplicados y espera el índice vectorial.")
    parser.add_argument("--timeout", type=int, default=180, help="Segundos máximos de espera del índice vectorial.")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    uri = os.getenv("MONGODB_URI")
    database_name = os.getenv("MONGODB_DB_NAME", "syncpulse_dev")
    if not uri or not database_name:
        parser.error("Configura MONGODB_URI y MONGODB_DB_NAME en el entorno o en .env.")
    if os.getenv("EMBEDDING_DIMENSIONS", str(VECTOR_DIMENSIONS)) != str(VECTOR_DIMENSIONS):
        parser.error(f"El contrato de Atlas requiere EMBEDDING_DIMENSIONS={VECTOR_DIMENSIONS}.")
    if args.timeout <= 0:
        parser.error("--timeout debe ser positivo.")

    try:
        asyncio.run(provision(uri, database_name, args.verify, args.timeout))
    except RuntimeError as error:
        parser.exit(1, f"{error}\n")
    except PyMongoError as error:
        code = getattr(error, "code", None)
        parser.exit(1, f"MongoDB no pudo aplicar o verificar los índices ({type(error).__name__}, código {code}).\n")


if __name__ == "__main__":
    sys.exit(main())
