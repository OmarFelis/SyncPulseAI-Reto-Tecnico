from time import monotonic

from pymongo.asynchronous.database import AsyncDatabase

from app.models.auth import Role
from app.models.topology import ProjectMember, ProjectTopology

COREPAY_PROJECT_ID = "corepay"
DEMO_MEMBER_IDS = {Role.TECH_LEAD: "elena", Role.DEVELOPER: "sofia"}
PROJECT_CACHE_TTL_SECONDS = 60
PROJECT_CACHE_CAPACITY = 256


class ProjectDirectory:
    def __init__(self) -> None:
        self._expires_at: dict[str, float] = {}

    async def prime(self, database: AsyncDatabase) -> None:
        projects = database.projects_topology.find(
            {}, {"_id": 0, "slug": 1}, limit=PROJECT_CACHE_CAPACITY, batch_size=PROJECT_CACHE_CAPACITY
        )
        async for project in projects:
            if isinstance(project.get("slug"), str):
                self._remember(project["slug"])

    async def contains(self, database: AsyncDatabase, project_id: str) -> bool:
        if self._expires_at.get(project_id, 0) > monotonic():
            return True
        if not await database.projects_topology.find_one({"slug": project_id}, {"_id": 1}):
            self._expires_at.pop(project_id, None)
            return False
        self._remember(project_id)
        return True

    def _remember(self, project_id: str) -> None:
        self._expires_at.pop(project_id, None)
        if len(self._expires_at) >= PROJECT_CACHE_CAPACITY:
            del self._expires_at[next(iter(self._expires_at))]
        self._expires_at[project_id] = monotonic() + PROJECT_CACHE_TTL_SECONDS


async def get_topology(database: AsyncDatabase, project_id: str) -> ProjectTopology | None:
    document = await database.projects_topology.find_one({"slug": project_id})
    return ProjectTopology.model_validate(document) if document else None


async def find_member(
    database: AsyncDatabase,
    project_ids: list[str],
    member_id: str,
    role: Role,
    *,
    demo_only: bool = False,
) -> ProjectMember | None:
    member_filter = {"member_id": member_id, "role": role.value}
    filters: dict[str, object] = {
        "slug": {"$in": project_ids},
        "members": {"$elemMatch": member_filter},
    }
    if demo_only:
        filters["is_demo"] = True
    document = await database.projects_topology.find_one(
        filters, {"_id": 0, "members": {"$elemMatch": member_filter}}
    )
    if not document or not document.get("members"):
        return None
    return ProjectMember.model_validate(document["members"][0])
