from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

DispatchToken = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
MessageId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class DeliveryClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: DispatchToken
    claim_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")]


class DeliveryCallback(DeliveryClaim):
    status: Literal["SENT", "FAILED"]
    provider_message_id: MessageId | None = None

    @model_validator(mode="after")
    def validate_message_id(self) -> "DeliveryCallback":
        if (self.status == "SENT") != (self.provider_message_id is not None):
            raise ValueError("SENT requiere provider_message_id y FAILED lo omite.")
        return self


class DeliveryResult(BaseModel):
    status: Literal["SENT", "FAILED"]
    provider_message_id: str | None = None
    error_code: str | None = None
    finished_at: datetime
