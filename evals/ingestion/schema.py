"""Pydantic v2 schemas for offline ingestion golden fixtures and evaluation scorecards."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from valuation_engine.schemas.common import ModelType


class CvmFieldAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    expected: float | int | str | bool | None
    rel_tol: float | None = None
    abs_tol: float | None = None
    note: str = ""


class CvmInvariant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    path: str
    op: Literal["gt", "ge", "lt", "le", "ne", "not_none", "eq"]
    value: float | int | str | bool | None = None
    note: str = ""


class PdfFactAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    pattern: str
    required: bool = True
    note: str = ""


class PdfExpectations(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expect_pdf_found: bool = True
    max_matched_pdfs: int | None = None
    required_facts: list[PdfFactAssertion] = Field(default_factory=list)
    max_pdf_chars: int = 35000
    max_truncated_slices: int | None = None


class MarkdownExpectations(BaseModel):
    model_config = ConfigDict(extra="forbid")

    must_contain: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)
    max_cvm_chars: int = 7000


class IngestionEvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str
    split: Literal["dev", "held_out"]
    modelo_esperado: ModelType
    ano_dfp: int = 2025
    ano_itr: int = 2026
    trimestre_itr: int = 3
    reference_year: int = 2026
    cvm_assertions: list[CvmFieldAssertion] = Field(default_factory=list)
    cvm_invariants: list[CvmInvariant] = Field(default_factory=list)
    pdf_assertions: PdfExpectations | None = None
    markdown_assertions: MarkdownExpectations = Field(default_factory=MarkdownExpectations)
    notes: str = ""


class CheckResult(BaseModel):
    model_config = ConfigDict()

    layer: Literal["route", "cvm", "pdf", "markdown"]
    name: str
    passed: bool
    actual: Any = None
    expected: str = ""
    note: str = ""


class LayerScore(BaseModel):
    model_config = ConfigDict()

    passed: int
    total: int
    pct: float


class CaseScore(BaseModel):
    model_config = ConfigDict()

    ticker: str
    split: Literal["dev", "held_out"]
    modelo_esperado: ModelType
    modelo_obtido: str | None = None
    cvm_chars: int = 0
    pdf_chars: int = 0
    matched_pdfs: int = 0
    truncated_slices: int = 0
    route_score: LayerScore
    cvm_score: LayerScore
    pdf_score: LayerScore | None = None
    markdown_score: LayerScore
    total_score: LayerScore
    checks: list[CheckResult] = Field(default_factory=list)


class SplitSummary(BaseModel):
    model_config = ConfigDict()

    split: str
    cases_count: int
    avg_total_pct: float
    avg_cvm_pct: float
    avg_pdf_pct: float | None = None
    avg_markdown_pct: float


class EvalSummary(BaseModel):
    model_config = ConfigDict()

    cases: list[CaseScore]
    splits: list[SplitSummary]
    overfitting_gap_pp: float | None = None
    overfitting_warning: bool = False
    all_passed: bool
