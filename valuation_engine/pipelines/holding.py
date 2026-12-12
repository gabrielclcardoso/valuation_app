"""Pipeline composicional de Valuation SOTP (Soma das Partes) para Holdings."""

import datetime

from valuation_engine.schemas.common import AuditMetadata, BazinInput
from valuation_engine.schemas.inputs import HoldingInput
from valuation_engine.schemas.outputs import HoldingDetails, ValidationOnlyResult, ValuationResult
from valuation_engine.steps.audit import validate_recency
from valuation_engine.steps.bazin import calculate_bazin
from valuation_engine.steps.bridge import calculate_sotp_nav, resolve_holding_stakes
from valuation_engine.steps.guardrails import apply_holding_guardrails


def validate_holding(
    req: HoldingInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValidationOnlyResult:
    """Executa validação pré-cálculo (Modo Cego) para Holdings.

    Valida recência, guardrails e integridade dos arquivos BlindValuationRef sem expor
    preços intrínsecos, NAV ou somas de mercado/intrínsecas no resumo.
    """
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
    params = apply_holding_guardrails(req)
    stakes = resolve_holding_stakes(req.participacoes)
    qtd_refs_cegas = sum(1 for s in stakes if s.fonte_preco_intrinseco == "valuation_ref")

    return ValidationOnlyResult(
        ticker=req.ticker,
        modelo="sotp_holding",
        audit=audit,
        guardrails=params.report,
        growth_validation=None,
        resumo_normalizacao={
            "qtd_participacoes": len(stakes),
            "qtd_refs_cegas": qtd_refs_cegas,
            "ke_holding_efetivo": round(params.ke_holding_efetivo, 2),
            "divida_liquida_holding_mi": round(float(req.divida_liquida_holding), 2),
            "despesas_adm_holding_mi": round(float(req.despesas_adm_holding), 2),
            "desconto_holding_pct": round(float(req.desconto_holding_pct), 2),
            "deduzir_despesas_do_desconto": req.deduzir_despesas_do_desconto,
            "num_acoes_holding": round(float(req.num_acoes_holding), 2),
        },
    )


def run_holding(
    req: HoldingInput,
    enforce_recency_audit: bool = True,
    reference_year: int | None = None,
) -> ValuationResult:
    """Executa pipeline completo SOTP Holding retornando ValuationResult canônico."""
    audit = validate_recency(req.audit, reference_year=reference_year) if enforce_recency_audit else req.audit
    params = apply_holding_guardrails(req)
    stakes = resolve_holding_stakes(req.participacoes)
    nav = calculate_sotp_nav(req, stakes, ke_holding_efetivo=params.ke_holding_efetivo)

    bazin = calculate_bazin(
        BazinInput(
            dpa=nav.dpa_holding_projetado,
            preco_teto_modelo=nav.preco_teto,
            pct_jcp=req.pct_jcp,
            aliquota_irrf_jcp=req.aliquota_irrf_jcp,
        )
    )

    detalhes = HoldingDetails(
        total_mercado_bruto_mi=nav.total_mercado_bruto_mi,
        total_intrinseco_bruto_mi=nav.total_intrinseco_bruto_mi,
        divida_liquida_holding_mi=round(float(req.divida_liquida_holding), 2),
        despesas_adm_holding_anual_mi=round(float(req.despesas_adm_holding), 2),
        vp_despesas_adm_holding_mi=nav.vp_despesas_adm_holding_mi,
        vazamento_pis_cofins_jcp_mi=nav.vazamento_pis_cofins_jcp_mi,
        taxa_desconto_holding_ke_pct=round(params.ke_holding_efetivo, 2),
        nav_mercado_liquido_mi=nav.nav_mercado_liquido_mi,
        nav_intrinseco_liquido_mi=nav.nav_intrinseco_liquido_mi,
        desconto_holding_adotado_pct=round(float(req.desconto_holding_pct), 2),
        desconto_holding_residual_intrinseco_pct=nav.desconto_holding_residual_intrinseco_pct,
        desconto_holding_residual_mercado_pct=nav.desconto_holding_residual_mercado_pct,
        dpa_holding_projetado=nav.dpa_holding_projetado,
        participacoes=stakes,
    )

    return ValuationResult(
        ticker=req.ticker,
        modelo="sotp_holding",
        preco_justo=nav.preco_justo,
        preco_teto=nav.preco_teto,
        margem_seguranca=round(float(req.margem_seguranca), 2),
        taxa_desconto_efetiva=round(params.ke_holding_efetivo, 2),
        cresc_perp_efetivo=3.5,
        num_acoes=round(float(req.num_acoes_holding), 2),
        audit=audit,
        guardrails=params.report,
        projecoes=[],
        cenarios=nav.cenarios,
        bazin=bazin,
        growth_validation=None,
        detalhes=detalhes,
        inputs=req,
    )
