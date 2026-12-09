"""Shared version-one wire format used by the web application."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Method = Literal["pdf-text", "ocr", "gemini", "manual", "fixture"]
State = Literal["extracted", "missing", "unreadable", "inferred"]
Outcome = Literal["Pass", "Fail", "Missing", "Unreadable", "Requires Review", "Not Applicable"]
Category = Literal["General consumer goods", "Cosmetic packaging", "Food packaging", "Electrical product labels"]
Severity = Literal["Minor", "Major", "Critical"]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)


class Evidence(WireModel):
    key: str = Field(min_length=1, max_length=100)
    value: str | None = Field(max_length=5000)
    state: State
    page: int | None = Field(gt=0)
    evidence: str = Field(max_length=2500)
    line: int | None = Field(gt=0, le=500)
    documentId: str = Field(min_length=1, max_length=100)
    method: Method
    review: Literal["Pending", "Accepted", "Rejected"] = "Pending"
    translated: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=100)


class Region(WireModel):
    text: str = Field(max_length=5000)
    confidence: float = Field(ge=0, le=100)
    points: list[Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=2, max_length=2)]] = Field(min_length=4, max_length=4)


class Page(WireModel):
    page: int = Field(gt=0)
    text: str = Field(max_length=100_000)
    confidence: float | None = Field(default=None, ge=0, le=100)
    regions: list[Region] | None = Field(default=None, max_length=1000)


class Extraction(WireModel):
    version: Literal[1] = 1
    documentId: str = Field(min_length=1, max_length=100)
    method: Method
    fields: list[Evidence] = Field(max_length=6500)
    pages: list[Page] = Field(max_length=100)
    durationMs: float = Field(ge=0)
    error: str | None = Field(default=None, max_length=500)

    def wire(self):
        data = self.model_dump(exclude_none=True)
        for raw, field in zip(data["fields"], self.fields, strict=True):
            raw.update(value=field.value, page=field.page, line=field.line)
        return data


class Rule(WireModel):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=500)
    description: str
    category: Category
    field: str
    operator: Literal["present", "exact", "ignore-case", "range", "date", "date-order", "min-length", "language", "pattern", "allowed", "compare", "conditional"]
    expected: str
    secondary: str
    severity: Severity
    jurisdiction: str
    source: str = Field(min_length=1)
    version: str = Field(min_length=1)
    effectiveDate: str
    evidence: str
    illustrative: bool


class Checklist(WireModel):
    id: str
    name: str
    rules: list[Rule] = Field(min_length=1, max_length=150)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError("Checklist identifiers must be unique")
        return self

