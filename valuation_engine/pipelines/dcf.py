"""Pipeline composicional de Valuation DCF por FCFF."""

import datetime

from valuation_engine.schemas.common import AuditMetadata, BazinInput
from valuation_engine.schemas.inputs import DCFInput
from valuation_engine.schemas.outputs import (
    DCFDetails,
    GrowthValidationResult,
    QuasiDebtResult,
    ValidationOnlyResult,
    ValuationResult,
)
from valuation_engine.steps.audit import validate_recency
from valuation_engine.steps.bazin import calculate_bazin
from valuation_engine.steps.bridge import bridge_ev_to_equity, calculate_quasi_debt
from valuation_engine.steps.discounting import (
    calculate_finite_concession_terminal,
    calculate_terminal_perpetuity,
    project_by_growth_rates,
    project_explicit_flows,
)
from valuation_engine.steps.growth import validate_growth_triangle
from valuation_engine.steps.guardrails import DCFEffectiveParams, apply_dcf_guardrails
from valuation_engine.steps.normalization import NormalizedDCFFlows, resolve_dcf_cash_flows


def _explicit_growth_rates(fluxos_efetivos: list[float]) -> list[float]:
    taxas: list[float] = []
    for i, fcf_t in enumerate(fluxos_efetivos):
        if i == 0:
            taxas.append(0.0)
        else:
            prev_fcf = float(fluxos_efetivos[i - 1])
            g_pct = round(((float(fcf_t) / prev_fcf) - 1.0) * 100.0, 2) if prev_fcf > 0 else 0.0
            taxas.append(g_pct)
    return taxas


def _prepare_dcf(
    req: DCFInput,
) -> tuple[DCFEffectiveParams, NormalizedDCFFlows, QuasiDebtResult, GrowthValidationResult]:
    params = apply_dcf_guardrails(req)
    flows = resolve_dcf_cash_flows(req)
    quasi_debt = calculate_quasi_debt(req.divida)

    if flows.is_j_curve and flows.fluxos_efetivos is not None:
        taxas_para_validacao = _explicit_growth_rates(flows.fluxos_efetivos)
    else:
        taxas_para_validacao = flows.taxas_efetivas

    gc = req.growth_context
    growth_validation = validate_growth_triangle(
        fclf_inicial=flows.fclf_inicial_efetivo,
        taxas_crescimento=taxas_para_validacao,
        cresc_perp=params.cresc_perp_efetivo,
        historico_fcf=gc.historico_fcf if gc else None,
        cagr_historico=gc.cagr_historico if gc else None,
        market_share_dinamica=gc.market_share_dinamica if gc else None,
        decomposicao_g1=gc.decomposicao_g1 if gc else None,
        analise_competitiva=gc.analise_competitiva if gc else "",
        validar_soma_g1=not flows.is_j_curve,
    )
    return params, flows, quasi_debt, growth_validation


def validate_dcf(
    req: DCFInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValidationOnlyResult:
    """Executa validação pré-cálculo (Modo Cego) para DCF por FCFF sem calcular preços ou EV/Equity."""
    audit = (
        validate_recency(req.audit, reference_year=reference_year)
        if enforce_recency_audit
        else (
            req.audit
            or AuditMetadata(
                ano_base=reference_year or datetime.datetime.now().year,
                trimestre_itr=4,
                fonte_evidencia="auditoria_nao_exigida",
            )
        )
    )
    params, flows, quasi_debt, growth_validation = _prepare_dcf(req)
    anos_proj = (
        len(flows.fluxos_efetivos)
        if (flows.is_j_curve and flows.fluxos_efetivos is not None)
        else len(flows.taxas_efetivas)
    )

    return ValidationOnlyResult(
        ticker=req.ticker,
        modelo="dcf_fcff",
        audit=audit,
        guardrails=params.report,
        growth_validation=growth_validation,
        resumo_normalizacao={
            "fclf_inicial_efetivo": round(flows.fclf_inicial_efetivo, 2),
            "is_j_curve": flows.is_j_curve,
            "anos_projecao": anos_proj,
            "deficit_capex": round(flows.deficit_capex, 2),
            "provisao_queima_caixa": round(flows.provisao_queima_caixa, 2),
            "wacc_efetivo": round(params.wacc_efetivo, 2),
            "cresc_perp_efetivo": round(params.cresc_perp_efetivo, 2),
            "divida_financeira_liquida": quasi_debt.divida_financeira_liquida,
            "divida_total_ajustada": quasi_debt.divida_total_ajustada,
            "usa_cenario_ajustado": quasi_debt.usa_cenario_ajustado,
        },
    )


def run_dcf(
    req: DCFInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValuationResult:
    """Executa pipeline completo de DCF por FCFF retornando ValuationResult canônico."""
    audit = validate_recency(req.audit, reference_year=reference_year) if enforce_recency_audit else req.audit
    params, flows, quasi_debt, growth_validation = _prepare_dcf(req)

    wacc_dec = params.wacc_efetivo / 100.0
    g_perp_dec = params.cresc_perp_efetivo / 100.0

    if flows.is_j_curve and flows.fluxos_efetivos is not None:
        projecoes, soma_pv, fcf_ultimo = project_explicit_flows(flows.fluxos_efetivos, wacc_dec)
    else:
        projecoes, soma_pv, fcf_ultimo = project_by_growth_rates(
            flows.fclf_inicial_efetivo,
            flows.taxas_efetivas,
            wacc_dec,
        )

    periodo_explicito = len(projecoes)
    if req.concessao is not None:
        terminal = calculate_finite_concession_terminal(
            fcf_ultimo_ano=fcf_ultimo,
            wacc_dec=wacc_dec,
            g_perp_dec=g_perp_dec,
            periodo_explicito=periodo_explicito,
            prazo_concessao_anos=req.concessao.prazo_concessao_anos,
            rab_indenizavel_mi=req.concessao.rab_indenizavel_mi,
            ipca_ref_dec=params.ipca_ref_dec,
        )
    else:
        terminal = calculate_terminal_perpetuity(
            fcf_ultimo_ano=fcf_ultimo,
            wacc_dec=wacc_dec,
            g_perp_dec=g_perp_dec,
            periodo_explicito=periodo_explicito,
        )

    bridge = bridge_ev_to_equity(
        soma_pv_fluxos=soma_pv,
        vp_terminal=terminal.vp_terminal,
        provisao_queima_caixa=flows.provisao_queima_caixa,
        quasi_debt=quasi_debt,
        num_acoes=req.num_acoes,
        margem_seguranca_pct=req.margem_seguranca,
    )

    bazin = calculate_bazin(
        BazinInput(
            dpa=req.dpa_projetado,
            preco_teto_modelo=bridge.preco_teto_oficial,
            pct_jcp=req.pct_jcp,
            aliquota_irrf_jcp=req.aliquota_irrf_jcp,
        )
    )

    detalhes = DCFDetails(
        fclf_inicial_efetivo=round(flows.fclf_inicial_efetivo, 2),
        soma_pv_fluxos=round(soma_pv, 2),
        terminal=terminal,
        deficit_capex=round(flows.deficit_capex, 2),
        provisao_queima_caixa=round(flows.provisao_queima_caixa, 2),
        enterprise_value_bruto=bridge.enterprise_value_bruto,
        enterprise_value=bridge.enterprise_value,
        equity_value=bridge.equity_value_oficial,
        divida=quasi_debt,
    )

    return ValuationResult(
        ticker=req.ticker,
        modelo="dcf_fcff",
        preco_justo=bridge.preco_justo_oficial,
        preco_teto=bridge.preco_teto_oficial,
        margem_seguranca=round(float(req.margem_seguranca), 2),
        taxa_desconto_efetiva=round(params.wacc_efetivo, 2),
        cresc_perp_efetivo=round(params.cresc_perp_efetivo, 2),
        num_acoes=round(float(req.num_acoes), 2),
        audit=audit,
        guardrails=params.report,
        projecoes=projecoes,
        cenarios=bridge.cenarios,
        bazin=bazin,
        growth_validation=growth_validation,
        detalhes=detalhes,
        inputs=req,
    )
