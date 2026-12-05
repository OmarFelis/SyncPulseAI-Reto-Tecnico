from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class EventState(StrEnum):
    QUEUED = "QUEUED"
    EXTRACTING = "EXTRACTING"
    CROSSING = "CROSSING"
    COMPLETED = "COMPLETED"
    IGNORED_NOISE = "IGNORED_NOISE"
    FAILED = "FAILED"


class EventSource(StrEnum):
    CONVERSATION = "CONVERSATION"
    GITHUB = "GITHUB"


class IncomingEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: Label
    idempotency_key: Label
    external_ref: Label
    external_url: HttpUrl | None = None
    occurred_at: AwareDatetime | None = None


class ConversationEvent(IncomingEvent):
    source: Literal["MEET", "DRIVE", "GMAIL"]
    title: Label | None = None
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    participants: list[Label] = Field(default_factory=list)


class GitHubFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: Annotated[str, StringConstraints(min_length=1)]
    status: Label | None = None
    previous_filename: Annotated[str, StringConstraints(min_length=1)] | None = None
    patch: str | None = None
    is_generated: bool = False
    is_binary: bool = False


class GitHubEvent(IncomingEvent):
    event_type: Literal["COMMIT", "PULL_REQUEST"]
    repo_full_name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")]
    author: Label | None = None
    branch: Label | None = None
    files: list[GitHubFile]


class AcceptedEvent(BaseModel):
    event_id: str
    state: EventState
    deduplicated: bool


class EventTelemetry(BaseModel):
    event_id: str
    project_id: str
    source: EventSource
    state: EventState
    received_at: datetime
    simulation_run_id: str | None = None
    simulation_scenario: str | None = None
    preprocessed_at: datetime | None = None
    extraction_started_at: datetime | None = None
    extracted_at: datetime | None = None
    crossed_at: datetime | None = None
    stage_metrics: dict[str, float] = Field(default_factory=dict)
    error_code: str | None = None
    error_detail: str | None = None
