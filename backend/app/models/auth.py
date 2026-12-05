from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictInt, StrictStr


class Role(StrEnum):
    TECH_LEAD = "TECH_LEAD"
    DEVELOPER = "DEVELOPER"


class SessionClaims(BaseModel):
    sub: StrictStr = Field(min_length=1)
    projects: set[StrictStr] = Field(min_length=1)
    role: Role
    iat: StrictInt
    exp: StrictInt


class DemoSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
    access_code: SecretStr | None = Field(default=None, max_length=256)


class MemberProfile(BaseModel):
    member_id: str
    display_name: str
    role: Role
    projects: list[str]


class DemoSessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    profile: MemberProfile
