from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Quote = Annotated[str, StringConstraints(min_length=1)]


class ExtractionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EvidenceFirst(ExtractionModel):
    reason: Text
    verbatim_snippet: Quote


class GovernanceSmell(EvidenceFirst):
    kind: Literal["ORPHAN_ACTION", "AMBIGUOUS_SCOPE", "UNRESOLVED_BLOCKER"]


class ModuleDecision(EvidenceFirst):
    module_id: Text
    canonical_statement: Text


class ConversationAtom(EvidenceFirst):
    primary_module_id: Text
    related_module_ids: list[Text]
    atom_kind: Literal["DECISION", "ACTION", "CONSTRAINT", "BLOCKER"]
    canonical_statement: Text


class ConversationExtraction(ExtractionModel):
    executive_summary: Text
    governance_smells: list[GovernanceSmell]
    module_decisions: list[ModuleDecision]
    extracted_atoms: list[ConversationAtom]


class CodeAtom(EvidenceFirst):
    file_path: Text
    primary_module_id: Text
    canonical_statement: Text


class GitHubExtraction(EvidenceFirst):
    file_path: Text
    is_internal_noise: bool
    extracted_atoms: list[CodeAtom]

    @model_validator(mode="after")
    def check_verdict(self) -> "GitHubExtraction":
        if self.is_internal_noise == bool(self.extracted_atoms):
            raise ValueError("El ruido interno no tiene átomos y un cambio relevante requiere al menos uno.")
        return self


class PatchLocation(ExtractionModel):
    file_id: Text
    start_line: Annotated[int, Field(ge=1)]
    end_line: Annotated[int, Field(ge=1)]


class LocatedCodeAtom(PatchLocation):
    reason: Text
    primary_module_id: Text
    canonical_statement: Text


class LocatedGitHubExtraction(ExtractionModel):
    reason: Text
    is_internal_noise: bool
    verdict_location: PatchLocation | None
    extracted_atoms: list[LocatedCodeAtom]

    @model_validator(mode="after")
    def check_verdict(self) -> "LocatedGitHubExtraction":
        if self.is_internal_noise == bool(self.extracted_atoms) or self.is_internal_noise != bool(self.verdict_location):
            raise ValueError("El ruido interno requiere solo verdict_location. Los cambios relevantes requieren átomos.")
        return self
