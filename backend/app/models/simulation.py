from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from app.models.ingest import Label


class Scenario(StrEnum):
    DRIFT_AND_BLINDSPOT = "DRIFT_AND_BLINDSPOT"
    DUPLICATE_SILENT_WIP = "DUPLICATE_SILENT_WIP"
    DEDUP_AND_EVOLUTION = "DEDUP_AND_EVOLUTION"


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: Label = "corepay"
    scenario: Scenario
    reset_before: bool = False


class AcceptedSimulation(BaseModel):
    run_id: str
    scenario: Scenario
    event_ids: list[str]
