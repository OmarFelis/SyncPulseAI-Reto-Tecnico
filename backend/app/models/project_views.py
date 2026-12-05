from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

ImpactState = Literal["OPEN", "ACKNOWLEDGED", "RESOLVED_ALIGNED", "DISMISSED_FALSE_POSITIVE"]
Severity = Literal["CRITICAL_BLOCKER", "WARNING"]
ACTIVE_IMPACT_STATES = ["OPEN", "ACKNOWLEDGED"]
CLOSED_IMPACT_STATES = ["RESOLVED_ALIGNED", "DISMISSED_FALSE_POSITIVE"]
Item = TypeVar("Item")


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    total: int
    page: int
    page_size: int


class ImpactSummary(BaseModel):
    id: str
    project_id: str
    impact_category: str
    severity: Severity
    confidence_score: float
    resolution_state: ImpactState
    target_module_id: str | None = None
    owner_member_id: str | None = None
    occurrence_count: int
    occurred_at: datetime
    latest_evidence_at: datetime | None = None
    simulation_run_id: str | None = None


class ImpactDetail(ImpactSummary):
    event_id: str
    agreement_ref_id: str | None = None
    origin_side: dict
    affected_side: dict
    evidence_timeline: list[dict]
    actionable_recommendation: str
    resolved_at: datetime | None = None
    resolved_by_member_id: str | None = None


class ImpactStateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: ImpactState


class MeetingSummary(BaseModel):
    id: str
    project_id: str
    source: str
    title: str | None = None
    executive_summary: str
    occurred_at: datetime
    clarity_score: int
    attendee_count: int
    missing_stakeholder_count: int


class MeetingDetail(MeetingSummary):
    event_id: str
    attendees: list[str]
    missing_stakeholders: list[dict]
    governance_smells: list[dict]
    impacts: list[ImpactSummary]


class GraphNode(BaseModel):
    id: str
    owner_member_id: str
    status: Literal["CRITICAL_BLOCKER", "WARNING", "ALIGNED"]
    color: Literal["red", "amber", "green"]
    active_impact_count: int


class GraphEdge(BaseModel):
    source: str
    target: str


class DependencyGraph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class NotificationItem(BaseModel):
    id: str
    project_id: str
    impact_id: str
    impact_category: str
    severity: Severity
    module_id: str | None = None
    is_read: bool
    created_at: datetime
    read_at: datetime | None = None
    external_delivery: dict | None = None


class NotificationPage(Page[NotificationItem]):
    unread_count: int


class MarkNotificationsRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notification_ids: list[str] = Field(default_factory=list, max_length=100)
    all: bool = False

    @model_validator(mode="after")
    def validate_selection(self) -> "MarkNotificationsRead":
        if self.all == bool(self.notification_ids) or any(not item.strip() for item in self.notification_ids):
            raise ValueError("Selecciona notification_ids o indica all=true.")
        return self


class NotificationReadResult(BaseModel):
    marked_read: int
    unread_count: int
