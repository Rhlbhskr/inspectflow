from datetime import date, datetime
from typing import Literal, Annotated

from pydantic import ConfigDict, Field, StringConstraints, field_validator, model_validator

from inspectflow_cli.models import Category, Evidence, Extraction, Outcome, Rule, Severity, WireModel

ID = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_:-][A-Za-z0-9_.:-]{0,99}$")]
Status = Literal["Draft", "Documents Uploaded", "Processing", "Awaiting Review", "Corrections Required", "Approved", "Archived"]
Kind = Literal["Invoice", "Product", "Artwork", "Supporting"]
ReviewDecision = Literal["Pending", "Accepted", "Rejected"]
Format = Literal["pdf", "docx", "xlsx", "zip"]


class RequestModel(WireModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Document(RequestModel):
    id: ID
    name: str = Field(min_length=1, max_length=150)
    kind: Kind
    mime: Literal["application/pdf", "image/jpeg", "image/png"]
    size: int = Field(gt=0, le=20 * 1024 * 1024)
    addedAt: str
    rotation: Literal[0, 90, 180, 270] = 0
    grayscale: bool = False
    contrast: bool = False
    extractions: list[Extraction] = Field(default_factory=list, max_length=100)


class Override(RequestModel):
    outcome: Outcome
    reason: str = Field(min_length=1, max_length=500)


class Finding(RequestModel):
    id: str = Field(min_length=1, max_length=500)
    rule: str
    field: str
    severity: Severity
    outcome: Outcome
    left: str | None = None
    right: str | None = None
    evidence: str = ""
    recommendation: str = ""
    recommendationAr: str = ""
    decision: ReviewDecision = "Pending"
    override: Override | None = None


class Audit(RequestModel):
    at: str
    actor: str
    action: str
    reason: str
    before: object | None = None
    after: object | None = None


class Comment(RequestModel):
    at: str
    author: str
    text: str = Field(min_length=1, max_length=4000)


def aware_datetime(value: str):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp requires a time zone")
    return value


class Inspection(RequestModel):
    version: Literal[1] = 1
    id: ID
    reference: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    client: str = Field(min_length=1, max_length=500)
    supplier: str = Field(min_length=1, max_length=500)
    category: Category
    date: str
    reviewer: str = Field(max_length=500)
    status: Status
    checklistId: ID
    rules: list[Rule] = Field(max_length=150)
    synthetic: bool
    createdAt: str
    updatedAt: str
    documents: list[Document] = Field(max_length=50)
    corrections: dict[str, Evidence]
    findings: list[Finding] = Field(max_length=20000)
    audit: list[Audit]
    comments: list[Comment]
    manualMinutes: float | None = Field(default=None, ge=0, le=100000)

    @field_validator("date")
    @classmethod
    def valid_date(cls, value):
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("Date must be ISO YYYY-MM-DD")
        return value

    @field_validator("createdAt", "updatedAt")
    @classmethod
    def valid_timestamp(cls, value):
        return aware_datetime(value)

    @model_validator(mode="after")
    def check_evidence(self):
        ids = {document.id for document in self.documents}
        if len(ids) != len(self.documents):
            raise ValueError("Duplicate document identifier")
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError("Duplicate rule identifier")
        for doc in self.documents:
            if any(run.documentId != doc.id or any(field.documentId != doc.id for field in run.fields) for run in doc.extractions):
                raise ValueError("Extraction evidence has an invalid document reference")
        if any(field.documentId not in ids | {"inspection"} for field in self.corrections.values()):
            raise ValueError("Correction has an invalid document reference")
        return self

    def wire(self):
        payload = self.model_dump(mode="json", exclude_none=True)
        payload["manualMinutes"] = self.manualMinutes
        for entry, document in zip(payload["documents"], self.documents, strict=True):
            entry["extractions"] = [run.wire() for run in document.extractions]
        for key, field in self.corrections.items():
            payload["corrections"][key].update(value=field.value, page=field.page, line=field.line)
        for entry, finding in zip(payload["findings"], self.findings, strict=True):
            entry.update(left=finding.left, right=finding.right)
        return payload


class ExtractRequest(RequestModel):
    documentId: ID
    method: Literal["local", "gemini", "compare"] = "local"
    language: Literal["eng", "ara", "eng+ara"] = "eng+ara"
    consent: bool = False


class AdviceRequest(RequestModel):
    task: Literal["recommend", "translate", "verify-extraction"]
    consent: Literal[True]
    rule: str = Field(default="", max_length=500)
    finding: str = Field(default="", max_length=100)
    evidence: str = Field(default="", max_length=2500)
    text: str = Field(default="", max_length=4000)
    field: str = Field(default="", max_length=100)
    value: str = Field(default="", max_length=2500)

