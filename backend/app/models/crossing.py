from typing import Annotated, Literal

from pydantic import Field

from app.models.extraction import ExtractionModel, Text

Verdict = Literal[
    "ALIGNED_NO_ISSUE", "UNRELATED", "SPEC_CODE_DRIFT", "CASCADING_IMPACT",
    "DUPLICATE_WORK", "SUPERSEDES_PREVIOUS_AGREEMENT",
]
Severity = Literal["CRITICAL_BLOCKER", "WARNING"]
Confidence = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class ForensicFinding(ExtractionModel):
    reason: Text
    candidate_id: Text
    verdict: Verdict
    severity: Severity | None
    confidence_score: Confidence
    actionable_recommendation: Text | None


class ForensicAnalysis(ExtractionModel):
    findings: list[ForensicFinding] = Field(max_length=8)


class TechnicalFinding(ForensicFinding):
    verdict: Literal["UNRELATED", "CASCADING_IMPACT", "DUPLICATE_WORK"]


class TechnicalAnalysis(ExtractionModel):
    findings: list[TechnicalFinding] = Field(max_length=8)


class AgreementReplacement(ExtractionModel):
    reason: Text
    candidate_id: Text
    confidence_score: Confidence


class AgreementReview(ExtractionModel):
    replacements: list[AgreementReplacement] = Field(max_length=8)
