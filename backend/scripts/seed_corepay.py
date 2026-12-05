"""Insert the CorePay demo topology into the development database."""

import asyncio
import sys

from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import Settings
from app.core.database import create_mongo_client
from app.models.auth import Role
from app.models.topology import ProjectMember, ProjectModule, ProjectTopology
from app.services.topology import COREPAY_PROJECT_ID, DEMO_MEMBER_IDS


def demo_member(member_id: str, name: str, role: Role) -> ProjectMember:
    return ProjectMember(
        member_id=member_id,
        display_name=name,
        role=role,
        emails=[f"{member_id}@corepay.example"],
        github_handle=f"corepay-{member_id}",
        meeting_aliases=list(dict.fromkeys((name, member_id))),
    )


def demo_module(module_id: str, owner: str, dependencies: list[str]) -> ProjectModule:
    return ProjectModule(
        module_id=module_id,
        repo_full_name=f"corepay/{module_id}",
        path_prefixes=[""],
        owner_member_id=owner,
        depends_on_module_ids=dependencies,
    )


COREPAY = ProjectTopology(
    slug=COREPAY_PROJECT_ID,
    display_name="CorePay",
    plan_tier="ENTERPRISE",
    members=[
        demo_member(DEMO_MEMBER_IDS[Role.TECH_LEAD], "Elena", Role.TECH_LEAD),
        demo_member("carlos", "Carlos", Role.DEVELOPER),
        demo_member(DEMO_MEMBER_IDS[Role.DEVELOPER], "Sofía", Role.DEVELOPER),
        demo_member("diego", "Diego", Role.DEVELOPER),
    ],
    modules=[
        demo_module("payments-api", "carlos", ["billing-webhooks"]),
        demo_module("mobile-checkout", "sofia", ["payments-api", "auth-service"]),
        demo_module("auth-service", "diego", []),
        demo_module("billing-webhooks", "elena", []),
    ],
)


async def seed(settings: Settings) -> str:
    async with create_mongo_client(settings.mongodb_uri) as client:
        collection = client[settings.mongodb_db_name].projects_topology
        selector = {"slug": COREPAY_PROJECT_ID}
        document = {**COREPAY.model_dump(mode="json"), "is_demo": True}

        try:
            result = await collection.update_one(selector, {"$setOnInsert": document}, upsert=True)
        except DuplicateKeyError:
            # Another initialization may already have inserted the unique slug.
            if not await collection.find_one(selector, {"_id": 1}):
                raise
        else:
            if result.upserted_id is not None:
                return "CorePay creado con 4 integrantes y 4 módulos."

        existing = await collection.find_one(selector, {"_id": 0, "is_demo": 1})
        if not existing or existing.get("is_demo") is not True:
            raise RuntimeError("CorePay ya existe y no está marcado como proyecto de demostración.")
        return "CorePay de demostración ya existe; se conservaron sus datos."


def main() -> int:
    settings = Settings.from_environment()
    if not settings.mongodb_uri or settings.mongodb_db_name != "syncpulse_dev":
        print("Configura MONGODB_URI y MONGODB_DB_NAME=syncpulse_dev en .env.", file=sys.stderr)
        return 2

    try:
        message = asyncio.run(seed(settings))
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    except (PyMongoError, ValueError, OSError):
        print("MongoDB no pudo aplicar la semilla de CorePay. Revisa el acceso a Atlas y el PEM.", file=sys.stderr)
        return 1

    print(f"{settings.mongodb_db_name}.projects_topology: {message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
