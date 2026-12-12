"""Pipeline composicional de Valuation para Operadoras de Saúde ANS (RN 569/2022)."""

import datetime

from valuation_engine.schemas.common import AuditMetadata, BazinInput
from valuation_engine.schemas.inputs import SaudeInput
from valuation_engine.schemas.outputs import SaudeDetails, ValidationOnlyResult, ValuationResult
from valuation_engine.steps.audit import validate_recency
from valuation_engine.steps.bazin import calculate_bazin
from valuation_engine.steps.bridge import apply_margin_of_safety
from valuation_engine.steps.discounting import project_saude_ans_ddm
from valuation_engine.steps.guardrails import apply_saude_guardrails


def validate_saude(
    req: SaudeInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValidationOnlyResult:
    """Executa validação pré-cálculo (Modo Cego) para Operadoras de Saúde ANS."""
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
    params = apply_saude_guardrails(req)

    return ValidationOnlyResult(
        ticker=req.ticker,
        modelo="saude_ans",
        audit=audit,
        guardrails=params.report,
        growth_validation=None,
        resumo_normalizacao={
            "receita_liquida_mi": round(float(req.receita_liquida), 2),
            "sinistralidade_mlr_pct": round(float(req.sinistralidade_mlr_pct), 2),
            "despesas_adm_comerciais_pct": round(float(req.despesas_adm_comerciais_pct), 2),
            "exigencia_capital_ans_pct": round(float(req.exigencia_capital_ans_pct), 2),
            "payout_sustentavel_pct": round(float(req.payout_sustentavel_pct), 2),
            "ke_efetivo": round(params.ke_efetivo, 2),
            "cresc_perp_efetivo": round(params.cresc_perp_efetivo, 2),
            "rf_nominal_pct": round(params.rf_nominal_pct, 4),
            "divida_liquida_deduzida_mi": 0.0,
            "reinvestir_retencao_voluntaria_no_float": req.reinvestir_retencao_voluntaria_no_float,
        },
    )


def run_saude(
    req: SaudeInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValuationResult:
    """Executa pipeline completo DDM Regulatório ANS retornando ValuationResult canônico."""
    audit = validate_recency(req.audit, reference_year=reference_year) if enforce_recency_audit else req.audit
    params = apply_saude_guardrails(req)
    ddm = project_saude_ans_ddm(req, params)

    preco_justo = round(ddm.preco_justo, 2)
    preco_teto_raw = apply_margin_of_safety(ddm.preco_justo, req.margem_seguranca)
    preco_teto = round(preco_teto_raw, 2)

    bazin = calculate_bazin(
        BazinInput(
            dpa=ddm.dpa_base,
            preco_teto_modelo=preco_teto,
            pct_jcp=req.pct_jcp,
            aliquota_irrf_jcp=req.aliquota_irrf_jcp,
        )
    )

    rf_base = float(req.ganhos_float) - float(req.despesas_juros_fixa)
    detalhes = SaudeDetails(
        receita_liquida_mi=round(float(req.receita_liquida), 2),
        sinistralidade_mlr_pct=round(float(req.sinistralidade_mlr_pct), 2),
        despesas_adm_comerciais_pct=round(float(req.despesas_adm_comerciais_pct), 2),
        fator_capital_ans_k_pct=round(float(req.exigencia_capital_ans_pct), 2),
        ganhos_float_mi=round(float(req.ganhos_float), 2),
        despesas_juros_fixa_mi=round(float(req.despesas_juros_fixa), 2),
        resultado_financeiro_liquido_mi=round(rf_base, 2),
        rf_nominal_pct=round(params.rf_nominal_pct, 4),
        lucro_liquido_projetado_mi=round(ddm.lucro_liquido_base_mi, 2),
        retencao_reserva_solvencia_ans_mi=round(ddm.retencao_ans_base_mi, 2),
        lucro_distribuivel_mi=round(ddm.lucro_distribuivel_base_mi, 2),
        reserva_livre_acumulada_mi=round(ddm.reserva_livre_acumulada_mi, 2),
        fcfe_regulatorio_terminal_mi=round(ddm.fcfe_regulatorio_terminal_mi, 2),
        payout_sustentavel_pct=round(float(req.payout_sustentavel_pct), 2),
        divida_liquida_deduzida_mi=0.0,
        dpa_ano_base=round(ddm.dpa_base, 4),
    )

    return ValuationResult(
        ticker=req.ticker,
        modelo="saude_ans",
        preco_justo=preco_justo,
        preco_teto=preco_teto,
        margem_seguranca=round(float(req.margem_seguranca), 2),
        taxa_desconto_efetiva=round(params.ke_efetivo, 2),
        cresc_perp_efetivo=round(params.cresc_perp_efetivo, 2),
        num_acoes=round(float(req.num_acoes), 2),
        audit=audit,
        guardrails=params.report,
        projecoes=ddm.projecoes,
        cenarios=[],
        bazin=bazin,
        growth_validation=None,
        detalhes=detalhes,
        inputs=req,
    )
