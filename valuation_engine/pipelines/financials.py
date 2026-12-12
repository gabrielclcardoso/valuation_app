"""Pipeline composicional de Valuation para Instituições Financeiras (Gordon & Clean Surplus DDM)."""

import datetime

from valuation_engine.schemas.common import AuditMetadata, BazinInput, ProjectionYear, ScenarioResult
from valuation_engine.schemas.inputs import FinancialsInput
from valuation_engine.schemas.outputs import FinancialsDetails, ValidationOnlyResult, ValuationResult
from valuation_engine.steps.audit import validate_recency
from valuation_engine.steps.bazin import calculate_bazin
from valuation_engine.steps.bridge import apply_margin_of_safety
from valuation_engine.steps.discounting import calculate_gordon_pvp, project_clean_surplus_ddm
from valuation_engine.steps.guardrails import apply_financials_guardrails


def validate_financials(
    req: FinancialsInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValidationOnlyResult:
    """Executa validação pré-cálculo (Modo Cego) para Bancos/Seguradoras sem calcular preços ou múltiplos."""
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
    params = apply_financials_guardrails(req)

    return ValidationOnlyResult(
        ticker=req.ticker,
        modelo="gordon_ddm",
        audit=audit,
        guardrails=params.report,
        growth_validation=None,
        resumo_normalizacao={
            "tipo": req.tipo,
            "vpa": round(float(req.vpa), 2),
            "roe_adotado_pct": round(params.roe_efetivo, 2),
            "roe_truncado_por_ciclo": params.roe_truncado_por_ciclo,
            "ke_efetivo": round(params.ke_efetivo, 2),
            "cresc_perp_efetivo": round(params.cresc_perp_efetivo, 2),
            "margem_seguranca_efetiva": round(params.margem_seguranca_efetiva, 2),
            "spread_ke_g_pct": params.spread_ke_g_pct,
            "limite_spread_nominal_pct": params.limite_spread_nominal_pct,
            "usa_ddm_multiestagio": bool(req.taxas_crescimento_dpa),
        },
    )


def run_financials(
    req: FinancialsInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValuationResult:
    """Executa pipeline completo Gordon Growth & Clean Surplus DDM retornando ValuationResult canônico."""
    audit = validate_recency(req.audit, reference_year=reference_year) if enforce_recency_audit else req.audit
    params = apply_financials_guardrails(req)

    gordon = calculate_gordon_pvp(
        vpa=req.vpa,
        roe_pct=params.roe_efetivo,
        ke_pct=params.ke_efetivo,
        cresc_perp_pct=params.cresc_perp_efetivo,
        payout_pct=req.payout,
        dpa_projetado=req.dpa_projetado,
    )

    projecoes: list[ProjectionYear] = []
    if req.taxas_crescimento_dpa:
        ddm_res = project_clean_surplus_ddm(
            vpa=req.vpa,
            roe_pct=params.roe_efetivo,
            ke_pct=params.ke_efetivo,
            cresc_perp_pct=params.cresc_perp_efetivo,
            dpa_base=gordon.dpa_base,
            lpa_teorico=gordon.lpa_teorico,
            payout_sustentavel_perp_dec=gordon.payout_sustentavel_perp_dec,
            taxas_crescimento_dpa=req.taxas_crescimento_dpa,
            alinhar_dpa_base_ano1=req.alinhar_dpa_base_ano1,
        )
        projecoes = ddm_res.projecoes
        preco_justo_ddm = ddm_res.preco_justo_ddm
        preco_justo_adotado = preco_justo_ddm
    else:
        preco_justo_ddm = gordon.preco_justo_gordon
        preco_justo_adotado = gordon.preco_justo_gordon

    preco_justo_final = round(preco_justo_adotado, 2)
    preco_teto_adotado = round(
        apply_margin_of_safety(preco_justo_final, params.margem_seguranca_efetiva),
        2,
    )

    bazin = calculate_bazin(
        BazinInput(
            dpa=gordon.dpa_base,
            preco_teto_modelo=preco_teto_adotado,
            pct_jcp=req.pct_jcp,
            aliquota_irrf_jcp=req.aliquota_irrf_jcp,
        )
    )

    total_proventos_ano = round(gordon.dpa_base * float(req.num_acoes), 2)
    p_l_justo = round(preco_justo_final / gordon.lpa_teorico, 2) if gordon.lpa_teorico > 0 else None
    yield_justo = (
        round((gordon.dpa_base / preco_justo_final) * 100.0, 2) if preco_justo_final > 0 else None
    )

    cenarios = [
        ScenarioResult(
            nome="modelo_gordon",
            descricao="Avaliação Patrimonial por ROE vs Custo de Capital (P/VP Justo)",
            preco_justo=round(gordon.preco_justo_gordon, 2),
            preco_teto=round(
                apply_margin_of_safety(gordon.preco_justo_gordon, params.margem_seguranca_efetiva),
                2,
            ),
            extras={"p_vp_justo": round(gordon.p_vp_justo, 3)},
        ),
        ScenarioResult(
            nome="modelo_ddm",
            descricao="Desconto dos Fluxos de Proventos Futuros (DDM)",
            preco_justo=round(preco_justo_ddm, 2),
            preco_teto=round(
                apply_margin_of_safety(preco_justo_ddm, params.margem_seguranca_efetiva),
                2,
            ),
        ),
    ]

    detalhes = FinancialsDetails(
        modelo_utilizado=f"Financeiro ({req.tipo.capitalize()}): Gordon Growth (ROE vs Ke) & DDM",
        vpa=round(float(req.vpa), 2),
        roe_adotado_pct=round(params.roe_efetivo, 2),
        ke_adotado_pct=round(params.ke_efetivo, 2),
        p_vp_justo_gordon=round(gordon.p_vp_justo, 3),
        p_l_justo_implicito=p_l_justo,
        dividend_yield_justo_pct=yield_justo,
        spread_ke_g_pct=params.spread_ke_g_pct,
        limite_spread_ke_g_pct=params.limite_spread_nominal_pct,
        payout_sustentavel_pct=round(gordon.payout_efetivo_pct, 2),
        payout_sustentavel_teorico_pct=round(gordon.payout_sustentavel_teorico_pct, 2),
        crescimento_sustentavel_payout_adotado_pct=round(gordon.g_sustentavel_payout_adotado_pct, 2),
        lpa_projetado=round(gordon.lpa_teorico, 2),
        dpa_ano_base=round(gordon.dpa_base, 4),
        total_proventos_ano_mi=total_proventos_ano,
    )

    return ValuationResult(
        ticker=req.ticker,
        modelo="gordon_ddm",
        preco_justo=preco_justo_final,
        preco_teto=preco_teto_adotado,
        margem_seguranca=round(params.margem_seguranca_efetiva, 2),
        taxa_desconto_efetiva=round(params.ke_efetivo, 2),
        cresc_perp_efetivo=round(params.cresc_perp_efetivo, 2),
        num_acoes=round(float(req.num_acoes), 2),
        audit=audit,
        guardrails=params.report,
        projecoes=projecoes,
        cenarios=cenarios,
        bazin=bazin,
        growth_validation=None,
        detalhes=detalhes,
        inputs=req,
    )
