"""Passos puros e composicionais do motor de valuation (SSOT)."""

from valuation_engine.steps.audit import validate_recency
from valuation_engine.steps.bazin import calculate_bazin
from valuation_engine.steps.bridge import (
    EquityBridgeResult,
    SOTPNavResult,
    apply_margin_of_safety,
    bridge_ev_to_equity,
    calculate_quasi_debt,
    calculate_sotp_nav,
    resolve_holding_stakes,
)
from valuation_engine.steps.discount_rate import (
    calculate_ke_capm,
    calculate_wacc,
    fisher_nominal_rate,
)
from valuation_engine.steps.discounting import (
    CleanSurplusDDMResult,
    GordonResult,
    SaudeDDMResult,
    calculate_finite_concession_terminal,
    calculate_gordon_pvp,
    calculate_terminal_perpetuity,
    project_by_growth_rates,
    project_clean_surplus_ddm,
    project_explicit_flows,
    project_saude_ans_ddm,
)
from valuation_engine.steps.growth import calculate_cagr, validate_growth_triangle
from valuation_engine.steps.guardrails import (
    DCFEffectiveParams,
    FinancialsEffectiveParams,
    HoldingEffectiveParams,
    SaudeEffectiveParams,
    apply_dcf_guardrails,
    apply_financials_guardrails,
    apply_holding_guardrails,
    apply_saude_guardrails,
)
from valuation_engine.steps.normalization import (
    NormalizedDCFFlows,
    compute_capex_deficit,
    derive_fcff,
    resolve_dcf_cash_flows,
)

__all__ = [
    # audit
    "validate_recency",
    # discount_rate
    "fisher_nominal_rate",
    "calculate_ke_capm",
    "calculate_wacc",
    # normalization
    "NormalizedDCFFlows",
    "derive_fcff",
    "compute_capex_deficit",
    "resolve_dcf_cash_flows",
    # guardrails
    "DCFEffectiveParams",
    "FinancialsEffectiveParams",
    "HoldingEffectiveParams",
    "SaudeEffectiveParams",
    "apply_dcf_guardrails",
    "apply_financials_guardrails",
    "apply_holding_guardrails",
    "apply_saude_guardrails",
    # growth
    "calculate_cagr",
    "validate_growth_triangle",
    # discounting
    "project_by_growth_rates",
    "project_explicit_flows",
    "calculate_terminal_perpetuity",
    "calculate_finite_concession_terminal",
    "GordonResult",
    "calculate_gordon_pvp",
    "CleanSurplusDDMResult",
    "project_clean_surplus_ddm",
    "SaudeDDMResult",
    "project_saude_ans_ddm",
    # bridge
    "EquityBridgeResult",
    "SOTPNavResult",
    "apply_margin_of_safety",
    "calculate_quasi_debt",
    "bridge_ev_to_equity",
    "resolve_holding_stakes",
    "calculate_sotp_nav",
    # bazin
    "calculate_bazin",
]
