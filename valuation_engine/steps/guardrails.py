"""Guardrails quantitativos, pisos nominais de Fisher, tetos de crescimento e penalizações graduais."""

from pydantic import BaseModel, ConfigDict

from valuation_engine.schemas.common import GuardrailAdjustment, GuardrailReport
from valuation_engine.schemas.inputs import DCFInput, FinancialsInput, HoldingInput, SaudeInput
from valuation_engine.steps.discount_rate import fisher_nominal_rate


class DCFEffectiveParams(BaseModel):
    model_config = ConfigDict()

    ipca_ref_pct: float
    ipca_ref_dec: float
    teto_g_perp: float
    rf_nominal_pct: float
    wacc_floor: float
    wacc_efetivo: float
    cresc_perp_efetivo: float
    tax_rate: float
    report: GuardrailReport


class FinancialsEffectiveParams(BaseModel):
    model_config = ConfigDict()

    roe_efetivo: float
    roe_truncado_por_ciclo: bool
    ke_efetivo: float
    cresc_perp_efetivo: float
    margem_seguranca_efetiva: float
    rf_nominal_pct: float | None = None
    limite_spread_nominal_pct: float
    spread_ke_g_pct: float
    report: GuardrailReport


class HoldingEffectiveParams(BaseModel):
    model_config = ConfigDict()

    rf_nominal_pct: float
    ke_holding_efetivo: float
    report: GuardrailReport


class SaudeEffectiveParams(BaseModel):
    model_config = ConfigDict()

    rf_nominal_pct: float
    rf_nominal_dec: float
    ke_efetivo: float
    cresc_perp_efetivo: float
    report: GuardrailReport


def apply_dcf_guardrails(req: DCFInput) -> DCFEffectiveParams:
    """Aplica guardrails do DCF por FCFF: piso de Fisher para WACC, teto g_perp, Telecom e validações."""
    ajustes: list[GuardrailAdjustment] = []
    alertas: list[str] = []

    decomp = req.growth_context.decomposicao_g1 if req.growth_context else None
    if decomp is not None:
        ipca_informado_pct = float(decomp[0])
        ipca_ref_dec = ipca_informado_pct / 100.0
        teto_g_perp = max(4.5, ipca_informado_pct + 1.0)
    else:
        ipca_informado_pct = 3.5
        ipca_ref_dec = 0.035
        teto_g_perp = 4.5

    tax_rate = float(req.divida.aliquota_ir_csll) / 100.0
    rf_nominal_pct = fisher_nominal_rate(req.ntnb, ipca_informado_pct)

    if req.alavancagem_otima_pct is not None and 0.0 < float(req.alavancagem_otima_pct) < 100.0:
        alpha = float(req.alavancagem_otima_pct) / 100.0
        wacc_floor = (1.0 - alpha) * (rf_nominal_pct + 2.5) + alpha * (rf_nominal_pct + 1.0) * (1.0 - tax_rate)
    else:
        wacc_floor = rf_nominal_pct + 1.5

    wacc_eff = max(float(req.wacc), wacc_floor)
    if wacc_eff > float(req.wacc):
        ajustes.append(
            GuardrailAdjustment(
                campo="wacc",
                valor_informado=round(float(req.wacc), 2),
                valor_aplicado=round(wacc_eff, 2),
                motivo="Piso nominal de Fisher aplicado ao WACC.",
            )
        )

    g_perp_eff = min(float(req.cresc_perp), teto_g_perp)
    if g_perp_eff < float(req.cresc_perp):
        ajustes.append(
            GuardrailAdjustment(
                campo="cresc_perp",
                valor_informado=round(float(req.cresc_perp), 2),
                valor_aplicado=round(g_perp_eff, 2),
                motivo=f"Teto estrutural de crescimento perpétuo ({teto_g_perp:.2f}%).",
            )
        )

    wacc_dec = wacc_eff / 100.0
    g_perp_dec = g_perp_eff / 100.0
    if wacc_dec <= g_perp_dec:
        raise ValueError(
            f"WACC ({wacc_eff}%) deve ser estritamente maior que o Crescimento Perpétuo ({g_perp_eff}%)."
        )
    if req.num_acoes <= 0:
        raise ValueError("O número de ações deve ser maior que zero.")
    if req.concessao is not None and int(req.concessao.prazo_concessao_anos) <= 0:
        raise ValueError("O prazo da concessão (prazo_concessao_anos) deve ser maior que zero.")

    teto_oligo = req.telecom.teto_crescimento_oligopolio if req.telecom else None
    ms_din = req.growth_context.market_share_dinamica if req.growth_context else None
    if teto_oligo is not None and ms_din == "estavel":
        if req.taxas_crescimento and req.taxas_crescimento[0] > teto_oligo:
            raise ValueError(
                f"Taxa de crescimento inicial (g1={req.taxas_crescimento[0]}%) supera o teto de oligopólio ({teto_oligo}%). "
                "Crescimento em Telecom (oligopólio maduro) exige ganho agressivo e documentado de ARPU. "
                "Reduza a taxa G1 ou altere o teto."
            )

    setor = req.audit.setor if req.audit else ""
    is_telecom = setor.lower() in ["telecom", "telecomunicações", "telecomunicacoes"] or req.ticker.upper().startswith(
        ("VIVT", "TIMS", "OIBR")
    )
    ifrs16_exp = req.telecom.ifrs16_expurgado if req.telecom else False
    if is_telecom and not ifrs16_exp:
        raise ValueError(
            "Para empresas de Telecomunicações, é obrigatório confirmar o expurgo do IFRS 16 da Dívida Financeira "
            "definindo 'telecom.ifrs16_expurgado: true' no JSON. Isso evita dupla penalização (considerando passivo de arrendamento "
            "como dívida ao mesmo tempo em que já reduz o FCF via EBITDA-AL)."
        )

    return DCFEffectiveParams(
        ipca_ref_pct=ipca_informado_pct,
        ipca_ref_dec=ipca_ref_dec,
        teto_g_perp=teto_g_perp,
        rf_nominal_pct=rf_nominal_pct,
        wacc_floor=wacc_floor,
        wacc_efetivo=wacc_eff,
        cresc_perp_efetivo=g_perp_eff,
        tax_rate=tax_rate,
        report=GuardrailReport(ajustes=ajustes, alertas=alertas),
    )


def apply_financials_guardrails(req: FinancialsInput) -> FinancialsEffectiveParams:
    """Aplica guardrails para Bancos e Seguradoras: cap ROE 10a, piso Fisher Ke, PDD, sinistralidade, acordo e spread."""
    ajustes: list[GuardrailAdjustment] = []
    alertas: list[str] = []

    roe_original = float(req.roe)
    roe_truncado_por_ciclo = False
    roe_eff = roe_original
    if req.roe_10a is not None and roe_original > float(req.roe_10a):
        roe_10a_val = float(req.roe_10a)
        gap_roe = round(roe_original - roe_10a_val, 6)
        if req.modo_penalizacao == "estrito":
            roe_eff = min(roe_original, roe_10a_val)
            roe_truncado_por_ciclo = round(roe_original - roe_eff, 6) >= 2.0
            ajustes.append(
                GuardrailAdjustment(
                    campo="roe",
                    valor_informado=round(roe_original, 2),
                    valor_aplicado=round(roe_eff, 2),
                    motivo="Cap de ROE pela média histórica de 10 anos (roe_10a).",
                )
            )
        else:
            if gap_roe >= 2.0:
                roe_eff = round(0.5 * roe_original + 0.5 * roe_10a_val, 2)
                roe_truncado_por_ciclo = True
                ajustes.append(
                    GuardrailAdjustment(
                        campo="roe",
                        valor_informado=round(roe_original, 2),
                        valor_aplicado=roe_eff,
                        motivo="Ponderação gradual entre ROE recorrente e média histórica de 10 anos (roe_10a).",
                    )
                )

    rf_nominal_pct: float | None = None
    ke_eff = float(req.ke)
    if req.ntnb is not None:
        rf_nominal_pct = fisher_nominal_rate(req.ntnb, req.ipca)
        spread_min = 2.0 if req.tipo == "seguradora" else 3.5
        ke_floor = rf_nominal_pct + spread_min
        ke_eff = max(float(req.ke), ke_floor)
        if ke_eff > float(req.ke):
            ajustes.append(
                GuardrailAdjustment(
                    campo="ke",
                    valor_informado=round(float(req.ke), 2),
                    valor_aplicado=round(ke_eff, 2),
                    motivo=f"Piso nominal de Fisher + spread mínimo ({spread_min:.1f}%).",
                )
            )

    margem_eff = float(req.margem_seguranca)

    if req.pdd_atual is not None and req.pdd_media_5a is not None:
        if float(req.pdd_atual) < float(req.pdd_media_5a):
            margem_antes = margem_eff
            if req.modo_penalizacao == "estrito":
                margem_eff = max(margem_eff, 35.0)
            else:
                desvio_pdd = (
                    round((float(req.pdd_media_5a) - float(req.pdd_atual)) / float(req.pdd_media_5a), 6)
                    if float(req.pdd_media_5a) > 0
                    else 1.0
                )
                if roe_truncado_por_ciclo:
                    alvo_pdd = 25.0
                else:
                    alvo_pdd = 25.0 if desvio_pdd <= 0.15 else 35.0
                margem_eff = max(margem_eff, alvo_pdd)
            if margem_eff != margem_antes:
                ajustes.append(
                    GuardrailAdjustment(
                        campo="margem_seguranca",
                        valor_informado=round(margem_antes, 2),
                        valor_aplicado=round(margem_eff, 2),
                        motivo="Cobertura de PDD abaixo da média de 5 anos.",
                    )
                )
                alertas.append(
                    f"Margem de segurança ajustada para >={margem_eff:.1f}% devido à cobertura de PDD abaixo da média de 5 anos."
                )

    if req.tipo == "seguradora":
        if req.sinistralidade_atual is not None and req.sinistralidade_media_5a is not None:
            if float(req.sinistralidade_atual) < 0 or float(req.sinistralidade_media_5a) < 0:
                raise ValueError("A sinistralidade não pode ser negativa.")
            if float(req.sinistralidade_atual) > float(req.sinistralidade_media_5a):
                margem_antes = margem_eff
                if req.modo_penalizacao == "estrito":
                    margem_eff = max(margem_eff, 35.0)
                else:
                    excesso_sinist = float(req.sinistralidade_atual) - float(req.sinistralidade_media_5a)
                    alvo_sinist = 25.0 if roe_truncado_por_ciclo else min(35.0, 20.0 + excesso_sinist * 1.5)
                    margem_eff = max(margem_eff, round(alvo_sinist, 2))
                if margem_eff != margem_antes:
                    ajustes.append(
                        GuardrailAdjustment(
                            campo="margem_seguranca",
                            valor_informado=round(margem_antes, 2),
                            valor_aplicado=round(margem_eff, 2),
                            motivo="Sinistralidade atual acima da média de 5 anos.",
                        )
                    )
                    alertas.append(
                        f"Margem de segurança ajustada para >={margem_eff:.1f}% devido à sinistralidade atual acima da média de 5 anos."
                    )

        if req.prazo_acordo_anos is not None:
            if float(req.prazo_acordo_anos) < 0:
                raise ValueError("O prazo do acordo não pode ser negativo.")
            if float(req.prazo_acordo_anos) < 10.0:
                margem_antes = margem_eff
                if req.modo_penalizacao == "estrito":
                    margem_eff = max(margem_eff, 40.0)
                else:
                    margem_acordo = 20.0 + 2.0 * max(0.0, 10.0 - float(req.prazo_acordo_anos))
                    margem_eff = max(margem_eff, round(margem_acordo, 2))
                if margem_eff != margem_antes:
                    ajustes.append(
                        GuardrailAdjustment(
                            campo="margem_seguranca",
                            valor_informado=round(margem_antes, 2),
                            valor_aplicado=round(margem_eff, 2),
                            motivo="Prazo do acordo de balcão bancassurance < 10 anos.",
                        )
                    )
                    alertas.append(
                        f"Margem de segurança ajustada para >={margem_eff:.1f}% devido ao prazo do acordo de balcão < 10 anos."
                    )

    g_perp_eff = min(float(req.cresc_perp), 4.5)
    if g_perp_eff < float(req.cresc_perp):
        ajustes.append(
            GuardrailAdjustment(
                campo="cresc_perp",
                valor_informado=round(float(req.cresc_perp), 2),
                valor_aplicado=round(g_perp_eff, 2),
                motivo="Hard cap estrutural de crescimento perpétuo (4.50%).",
            )
        )

    ke_dec = ke_eff / 100.0
    g_perp_dec = g_perp_eff / 100.0
    if ke_dec <= g_perp_dec:
        raise ValueError(
            f"O Custo de Capital Próprio Ke ({ke_eff}%) deve ser estritamente maior que o Crescimento Perpétuo ({g_perp_eff}%)."
        )
    if float(req.vpa) <= 0:
        raise ValueError("O VPA (Valor Patrimonial por Ação) deve ser maior que zero.")
    if float(req.num_acoes) <= 0:
        raise ValueError("O número de ações deve ser maior que zero.")

    spread_ke_g = round(ke_eff - g_perp_eff, 2)
    if rf_nominal_pct is not None and req.ntnb is not None:
        limite_spread_nominal = max(
            round(10.5 + max(0.0, float(req.ntnb) - 6.0), 2),
            round(rf_nominal_pct + 6.0 - g_perp_eff, 2),
        )
    else:
        limite_spread_nominal = 10.5

    if spread_ke_g > limite_spread_nominal:
        alertas.append(
            f"Spread (Ke - g) de {spread_ke_g:.2f}% é excessivo para perpetuidade (limite dinâmico de {limite_spread_nominal:.2f}%), "
            "indicando provável sobretaxação de Ke."
        )

    return FinancialsEffectiveParams(
        roe_efetivo=roe_eff,
        roe_truncado_por_ciclo=roe_truncado_por_ciclo,
        ke_efetivo=ke_eff,
        cresc_perp_efetivo=g_perp_eff,
        margem_seguranca_efetiva=margem_eff,
        rf_nominal_pct=rf_nominal_pct,
        limite_spread_nominal_pct=round(limite_spread_nominal, 2),
        spread_ke_g_pct=spread_ke_g,
        report=GuardrailReport(ajustes=ajustes, alertas=alertas),
    )


def apply_holding_guardrails(req: HoldingInput) -> HoldingEffectiveParams:
    """Aplica guardrails para SOTP Holding: piso Fisher Ke + 2.0% e validações estruturais."""
    ajustes: list[GuardrailAdjustment] = []
    rf_nominal_pct = fisher_nominal_rate(req.ntnb, req.ipca)
    ke_eff = max(float(req.ke_holding), rf_nominal_pct + 2.0)

    if ke_eff > float(req.ke_holding):
        ajustes.append(
            GuardrailAdjustment(
                campo="ke_holding",
                valor_informado=round(float(req.ke_holding), 2),
                valor_aplicado=round(ke_eff, 2),
                motivo="Piso nominal de Fisher + 2.0% para holding.",
            )
        )

    if req.num_acoes_holding <= 0:
        raise ValueError("O número de ações da holding deve ser maior que zero.")
    if not req.participacoes:
        raise ValueError("A holding deve possuir ao menos uma participação societária/investida no SOTP.")

    return HoldingEffectiveParams(
        rf_nominal_pct=rf_nominal_pct,
        ke_holding_efetivo=ke_eff,
        report=GuardrailReport(ajustes=ajustes, alertas=[]),
    )


def apply_saude_guardrails(req: SaudeInput) -> SaudeEffectiveParams:
    """Aplica guardrails para Operadoras de Saúde ANS: piso Fisher Ke + 2.0% e cap g_perp <= 4.5%."""
    ajustes: list[GuardrailAdjustment] = []
    rf_nominal_pct = fisher_nominal_rate(req.ntnb, req.ipca)
    rf_nominal_dec = rf_nominal_pct / 100.0

    ke_eff = max(float(req.ke), rf_nominal_pct + 2.0)
    if ke_eff > float(req.ke):
        ajustes.append(
            GuardrailAdjustment(
                campo="ke",
                valor_informado=round(float(req.ke), 2),
                valor_aplicado=round(ke_eff, 2),
                motivo="Piso nominal de Fisher + 2.0% para operadoras de saúde.",
            )
        )

    g_perp_eff = min(float(req.cresc_perp), 4.5)
    if g_perp_eff < float(req.cresc_perp):
        ajustes.append(
            GuardrailAdjustment(
                campo="cresc_perp",
                valor_informado=round(float(req.cresc_perp), 2),
                valor_aplicado=round(g_perp_eff, 2),
                motivo="Hard cap estrutural de crescimento perpétuo (4.50%).",
            )
        )

    ke_dec = ke_eff / 100.0
    g_perp_dec = g_perp_eff / 100.0
    if ke_dec <= g_perp_dec:
        raise ValueError(f"Ke ({ke_eff}%) deve ser maior que o Crescimento Perpétuo ({g_perp_eff}%).")
    if req.num_acoes <= 0:
        raise ValueError("O número de ações deve ser maior que zero.")

    return SaudeEffectiveParams(
        rf_nominal_pct=rf_nominal_pct,
        rf_nominal_dec=rf_nominal_dec,
        ke_efetivo=ke_eff,
        cresc_perp_efetivo=g_perp_eff,
        report=GuardrailReport(ajustes=ajustes, alertas=[]),
    )
