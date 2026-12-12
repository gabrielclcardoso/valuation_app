"""Orquestrador unificado dos pipelines de validação e execução de valuation (SSOT)."""

from typing import Any

from pydantic import TypeAdapter

from valuation_engine.pipelines.dcf import run_dcf, validate_dcf
from valuation_engine.pipelines.financials import run_financials, validate_financials
from valuation_engine.pipelines.holding import run_holding, validate_holding
from valuation_engine.pipelines.saude import run_saude, validate_saude
from valuation_engine.schemas.inputs import (
    DCFInput,
    FinancialsInput,
    HoldingInput,
    SaudeInput,
    ValuationRequest,
)
from valuation_engine.schemas.outputs import ValidationOnlyResult, ValuationResult

_REQUEST_ADAPTER: TypeAdapter[ValuationRequest] = TypeAdapter(ValuationRequest)


def _coerce_request(req: ValuationRequest | dict[str, Any]) -> ValuationRequest:
    if isinstance(req, (DCFInput, FinancialsInput, HoldingInput, SaudeInput)):
        return req
    return _REQUEST_ADAPTER.validate_python(req)


def validate_valuation_request(
    req: ValuationRequest | dict[str, Any],
    reference_year: int | None = None,
) -> ValidationOnlyResult:
    """Executa validação pré-cálculo (Modo Cego) para qualquer modelo de ValuationRequest."""
    parsed = _coerce_request(req)
    if isinstance(parsed, DCFInput):
        return validate_dcf(parsed, enforce_recency_audit=True, reference_year=reference_year)
    if isinstance(parsed, FinancialsInput):
        return validate_financials(parsed, enforce_recency_audit=True, reference_year=reference_year)
    if isinstance(parsed, HoldingInput):
        return validate_holding(parsed, enforce_recency_audit=True, reference_year=reference_year)
    return validate_saude(parsed, enforce_recency_audit=True, reference_year=reference_year)


def run_valuation(
    req: ValuationRequest | dict[str, Any],
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValuationResult:
    """Executa o pipeline completo de valuation para qualquer modelo de ValuationRequest."""
    parsed = _coerce_request(req)
    if isinstance(parsed, DCFInput):
        return run_dcf(parsed, enforce_recency_audit=enforce_recency_audit, reference_year=reference_year)
    if isinstance(parsed, FinancialsInput):
        return run_financials(parsed, enforce_recency_audit=enforce_recency_audit, reference_year=reference_year)
    if isinstance(parsed, HoldingInput):
        return run_holding(parsed, enforce_recency_audit=enforce_recency_audit, reference_year=reference_year)
    return run_saude(parsed, enforce_recency_audit=enforce_recency_audit, reference_year=reference_year)
