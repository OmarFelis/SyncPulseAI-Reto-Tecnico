from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from app.models.auth import Role


class ProjectMember(BaseModel):
    member_id: str
    display_name: str
    role: Role
    emails: list[str]
    github_handle: str
    meeting_aliases: list[str]


class ProjectModule(BaseModel):
    module_id: str
    repo_full_name: str
    path_prefixes: list[str]
    owner_member_id: str
    depends_on_module_ids: list[str]


class TopologyFields(BaseModel):
    display_name: str
    plan_tier: Literal["FREE", "ENTERPRISE"]
    members: list[ProjectMember]
    modules: list[ProjectModule]


class ProjectTopology(TopologyFields):
    slug: str


class TopologyUpdate(TopologyFields):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_references(self) -> "TopologyUpdate":
        members = {member.member_id for member in self.members}
        modules = {module.module_id for module in self.modules}
        if len(members) != len(self.members) or len(modules) != len(self.modules):
            raise ValueError("Los identificadores de miembros y módulos deben ser únicos.")
        for module in self.modules:
            if module.owner_member_id not in members:
                raise ValueError(f"El dueño del módulo {module.module_id} debe existir en la topología.")
            if module.module_id in module.depends_on_module_ids or set(module.depends_on_module_ids) - modules:
                raise ValueError(f"Las dependencias de {module.module_id} deben apuntar a otros módulos existentes.")
        return self
