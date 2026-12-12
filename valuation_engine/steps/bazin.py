"""Passo transversal para cálculo de métricas previdenciárias de Décio Bazin (com IRRF sobre JCP)."""

from valuation_engine.schemas.common import BazinInput, BazinResult


def calculate_bazin(params: BazinInput) -> BazinResult | None:
    """Calcula Preços Tetos de Bazin (6% e 8%) e Yield-on-Cost líquido sobre o Preço Teto do modelo."""
    if params.dpa <= 0:
        return None

    dpa_bruto = float(params.dpa)
    jcp_ratio = max(0.0, min(1.0, float(params.pct_jcp) / 100.0))
    irrf_rate = min(1.0, max(0.0, float(params.aliquota_irrf_jcp) / 100.0))

    fator_liquido = (1.0 - jcp_ratio) + (jcp_ratio * (1.0 - irrf_rate))
    dpa_liquido = dpa_bruto * fator_liquido

    teto_padrao = dpa_liquido / params.taxa_padrao if params.taxa_padrao > 0 else 0.0
    teto_exigente = dpa_liquido / params.taxa_exigente if params.taxa_exigente > 0 else 0.0

    yoc_no_teto = (
        (dpa_liquido / params.preco_teto_modelo * 100.0)
        if params.preco_teto_modelo > 0
        else 0.0
    )

    return BazinResult(
        dpa_projetado=round(dpa_liquido, 4),
        dpa_bruto=round(dpa_bruto, 4),
        dpa_liquido=round(dpa_liquido, 4),
        pct_jcp=round(float(params.pct_jcp), 1),
        aliquota_irrf_jcp=round(float(params.aliquota_irrf_jcp), 1),
        taxa_padrao_pct=round(params.taxa_padrao * 100.0, 1),
        taxa_exigente_pct=round(params.taxa_exigente * 100.0, 1),
        preco_teto_bazin_6pct=round(teto_padrao, 2),
        preco_teto_bazin_8pct=round(teto_exigente, 2),
        yield_on_cost_no_preco_teto_modelo=round(yoc_no_teto, 2),
    )
