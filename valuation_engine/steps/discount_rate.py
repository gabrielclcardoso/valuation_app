"""Cálculo de taxa livre de risco nominal (Fisher), Custo de Capital Próprio (CAPM) e WACC."""

from valuation_engine.schemas.common import WACCInput, WACCResult


def fisher_nominal_rate(real_rate_pct: float, ipca_pct: float = 3.5) -> float:
    """Converte taxa real em taxa nominal via equação de Fisher mantendo precisão total interna.

    Exemplo: NTN-B 5.0% e IPCA 3.5% -> 8.675%
    """
    return ((1.0 + float(real_rate_pct) / 100.0) * (1.0 + float(ipca_pct) / 100.0) - 1.0) * 100.0


def calculate_ke_capm(
    ntnb_real: float,
    beta: float,
    erp: float = 5.5,
    ipca: float = 3.5,
    spread_estatal: float = 0.0,
) -> float:
    """Calcula o Custo do Capital Próprio nominal (Ke) em % a.a. via CAPM em BRL."""
    rf_nom = fisher_nominal_rate(ntnb_real, ipca)
    return rf_nom + (float(beta) * float(erp)) + float(spread_estatal)


def calculate_wacc(params: WACCInput) -> WACCResult:
    """Calcula Rf nominal (Fisher), Ke (CAPM), Kd líquido (se informado) e WACC nominal."""
    rf_nom = fisher_nominal_rate(params.ntnb_real, params.ipca)
    ke_val = rf_nom + (float(params.beta) * float(params.erp)) + float(params.spread_estatal)

    equity_ratio = float(params.equity_ratio)
    debt_ratio = 1.0 - equity_ratio

    if debt_ratio > 0.0 and params.kd_bruto is None:
        raise ValueError(
            "Para equity_ratio < 1.0 (estrutura alavancada), é obrigatório informar 'kd_bruto'."
        )

    if params.aliquota_ir < 0.0 or params.aliquota_ir > 100.0:
        raise ValueError(f"Alíquota de IR/CSLL inválida: {params.aliquota_ir}%.")

    tax_rate = float(params.aliquota_ir) / 100.0
    kd_liq: float | None = None
    if params.kd_bruto is not None:
        kd_liq = float(params.kd_bruto) * (1.0 - tax_rate)

    if debt_ratio > 0.0 and kd_liq is not None:
        wacc_val = (equity_ratio * ke_val) + (debt_ratio * kd_liq)
    else:
        wacc_val = ke_val

    return WACCResult(
        rf_nominal=round(rf_nom, 4),
        ke=round(ke_val, 2),
        kd_liquido=round(kd_liq, 2) if kd_liq is not None else None,
        equity_ratio=round(equity_ratio, 4),
        debt_ratio=round(debt_ratio, 4),
        wacc=round(wacc_val, 2),
    )
