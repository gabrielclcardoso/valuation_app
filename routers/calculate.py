from fastapi import APIRouter, Depends, HTTPException

from security import get_current_user_id
from valuation_engine.pipelines.runner import run_valuation
from valuation_engine.routing.router import RouteDecision, route_company
from valuation_engine.schemas.common import WACCInput, WACCResult
from valuation_engine.schemas.inputs import ValuationRequest
from valuation_engine.schemas.outputs import ValuationResult
from valuation_engine.steps.discount_rate import calculate_wacc

router = APIRouter(prefix="/api", tags=["Cálculo SSOT"])


@router.post(
    "/calculate",
    dependencies=[Depends(get_current_user_id)],
    response_model=ValuationResult,
)
def api_calculate(req: ValuationRequest):
    try:
        return run_valuation(req, enforce_recency_audit=False)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/calculate/wacc",
    dependencies=[Depends(get_current_user_id)],
    response_model=WACCResult,
)
def api_calculate_wacc(req: WACCInput):
    try:
        return calculate_wacc(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/route/{ticker}",
    dependencies=[Depends(get_current_user_id)],
    response_model=RouteDecision,
)
def api_route_company(ticker: str, setor: str = ""):
    return route_company(ticker, setor=setor)
