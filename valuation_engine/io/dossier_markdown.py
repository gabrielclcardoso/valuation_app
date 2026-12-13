"""Formatação de dossiês em texto/Markdown preservando estritamente o Modo Cego (Blind Valuation)."""

import json
from pathlib import Path

from valuation_engine.routing.router import route_company
from valuation_engine.schemas.common import GuardrailReport, ModelType
from valuation_engine.schemas.ingestion import (
    BalanceSheetSnapshot, CvmAccountingDossier, IndividualHoldingSnapshot, PdfDossier, PeriodFinancials,
)
from valuation_engine.schemas.outputs import (
    DCFDetails, FinancialsDetails, GrowthValidationResult, HoldingDetails,
    QuasiDebtResult, SaudeDetails, ValidationOnlyResult, ValuationResult,
)

_FORBIDDEN_VALIDATION_KEYS = frozenset({
    "preco_justo", "preco_teto", "preco_justo_intrinseco", "enterprise_value", "equity_value",
    "valor_intrinseco_bruto_mi", "valor_mercado_bruto_mi", "total_intrinseco_bruto_mi", "total_mercado_bruto_mi",
    "nav_mercado_liquido_mi", "nav_intrinseco_liquido_mi", "p_vp_justo_gordon", "p_l_justo_implicito",
    "dividend_yield_justo_pct", "preco_teto_bazin_6pct", "preco_teto_bazin_8pct",
})

_METRIC_DEFS: dict[str, tuple[str, str]] = {
    "rev": ("Receita Líquida (`3.01`)", "receita_liquida_mi"),
    "gp": ("Resultado Bruto (`3.03`)", "resultado_bruto_mi"),
    "ebit": ("EBIT (`3.05`)", "ebit_mi"),
    "da": ("Depreciação & Amortização (`DFC`)", "depreciacao_amortizacao_mi"),
    "ebitda": ("EBITDA Contábil Aprox. (`EBIT + D&A`)", "ebitda_contabil_aprox_mi"),
    "mep": ("Equivalência Patrimonial", "equivalencia_patrimonial_mi"),
    "fin": ("Resultado Financeiro Líquido", "resultado_financeiro_mi"),
    "ll": ("Lucro Líquido Controlador", "lucro_liquido_controlador_mi"),
    "roe": ("ROE Contábil (`LL / PL Controlador` %)", "roe_contabil_pct"),
    "fco": ("Fluxo de Caixa Operacional (`FCO 6.01`)", "fco_reportado_mi"),
    "jfco": ("Juros Pagos no FCO (`6.01`)", "juros_pagos_fco_mi"),
    "jfin": ("Juros Pagos no Financiamento (`6.03`)", "juros_pagos_financiamento_mi"),
    "jarr": ("Juros de Arrendamento Pagos (IFRS 16)", "juros_arrendamento_pagos_mi"),
    "parr": ("Principal de Arrendamento Pago (IFRS 16)", "principal_arrendamento_pago_mi"),
    "capex": ("CapEx Caixa (`Imob + Intang + Contratual`)", "capex_imobilizado_intangivel_mi"),
    "divp": ("Dividendos e JCP Pagos (`6.03`)", "dividendos_jcp_pagos_mi"),
    "divr": ("Dividendos e JCP Recebidos", "dividendos_jcp_recebidos_mi"),
    "fcff_com": ("**FCFF Contábil (Com IFRS 16 na Dívida)**", "fcff_contabil_com_ifrs16_mi"),
    "fcff_ex": ("**FCFF Contábil (Ex-IFRS 16 / Lease Deduzido)**", "fcff_contabil_ex_ifrs16_mi"),
}

_EARNINGS_KEYS = ("rev", "mep", "ebit", "fin", "ll", "roe", "divp", "divr")
_METRICS_BY_MODEL: dict[ModelType, tuple[str, ...]] = {
    "dcf_fcff": (
        "rev", "ebit", "da", "ebitda", "mep", "fin", "ll", "roe",
        "fco", "jfco", "jfin", "jarr", "parr", "capex", "divp", "divr", "fcff_com", "fcff_ex",
    ),
    "gordon_ddm": _EARNINGS_KEYS,
    "sotp_holding": _EARNINGS_KEYS,
    "saude_ans": ("rev", "gp", "ebit", "fin", "ll", "roe", "divp", "divr"),
}

_LATEST_ZERO_CHECKS: dict[ModelType, tuple[tuple[str, str], ...]] = {
    "dcf_fcff": (
        ("receita_liquida_mi", "Receita Líquida zerada (`0.00`) em `{p}` (campo crítico para DCF)."),
        ("depreciacao_amortizacao_mi", "Depreciação & Amortização zerada (`0.00`) em `{p}` (verificar DFC CVM)."),
        ("capex_imobilizado_intangivel_mi", "CapEx Caixa zerado (`0.00`) em `{p}` (verificar investimentos no release)."),
    ),
    "gordon_ddm": (
        ("lucro_liquido_controlador_mi", "Lucro Líquido Controlador zerado (`0.00`) em `{p}` (crítico para Gordon/DDM)."),
        ("dividendos_jcp_pagos_mi", "Dividendos e JCP Pagos zerados (`0.00`) em `{p}` — verificar payout no release."),
    ),
    "sotp_holding": (("equivalencia_patrimonial_mi", "Equivalência Patrimonial zerada (`0.00`) em `{p}` para holding SOTP."),),
    "saude_ans": (
        ("receita_liquida_mi", "Receita Líquida (contraprestações) zerada (`0.00`) em `{p}`."),
        ("lucro_liquido_controlador_mi", "Lucro Líquido Controlador zerado (`0.00`) em `{p}`."),
    ),
}


def _fmt_mi(value: float) -> str:
    """Formata valor monetário em R$ milhões."""
    return f"R$ {value:,.2f} Mi"


def _fmt_cell(val: object) -> str:
    """Formata célula numérica da tabela DRE/DFC ou 'N/D' quando indisponível."""
    return f"{val:,.2f}" if isinstance(val, (int, float)) and not isinstance(val, bool) else "N/D"


def _banner(*titles: str, width: int = 65, leading_blank: bool = False) -> list[str]:
    """Constrói cabeçalho padronizado delimitado por barras horizontais."""
    sep = "=" * width
    return ["", sep, *titles, sep] if leading_blank else [sep, *titles, sep]


def _pct_jump(prev: float, curr: float) -> float | None:
    """Retorna variação percentual entre dois valores ou None se base nula."""
    return (curr - prev) / abs(prev) * 100.0 if abs(prev) > 0 else None


def _render_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    """Renderiza tabela Markdown com alinhamento numérico à direita nas colunas de valores."""
    return [
        "| " + " | ".join(headers) + " |",
        "|---|" + "|".join("---:" for _ in headers[1:]) + "|",
        *("| " + " | ".join(row) + " |" for row in rows),
    ]


def _format_growth_validation_lines(val_cresc: GrowthValidationResult) -> list[str]:
    """Formata os indicadores de ancoragem e coerência do crescimento."""
    lines: list[str] = []
    if val_cresc.cagr_historico_pct is not None:
        cagr_txt = f"• Âncora Histórica (FCFF): CAGR de {val_cresc.cagr_historico_pct:.2f}% a.a."
        if val_cresc.media_historica_fcf is not None and val_cresc.desvio_ano_base_pct is not None:
            cagr_txt += f" (Média: {_fmt_mi(val_cresc.media_historica_fcf)} | Desvio ano-base: {val_cresc.desvio_ano_base_pct:+.1f}%)"
        lines.append(cagr_txt)
    if val_cresc.market_share_dinamica:
        extra = f" ({val_cresc.analise_competitiva})" if val_cresc.analise_competitiva else ""
        lines.append(f"• Dinâmica de Market Share: {val_cresc.market_share_dinamica.upper()}{extra}")
    if val_cresc.decomposicao_g1 is not None:
        dec = val_cresc.decomposicao_g1
        lines.append(
            f"• Decomposição da Taxa g1 ({dec.g1_adotado:.2f}%): IPCA ({dec.ipca:.2f}%) + "
            f"Volume Setor ({dec.volume_setor:.2f}%) + Share/Pricing ({dec.market_share_pricing:.2f}%)"
        )
    if val_cresc.mensagem_coerencia:
        prefix = "✓" if val_cresc.status_coerencia == "coerente" else "⚠"
        lines.append(f"• {prefix} Coerência de Crescimento: {val_cresc.mensagem_coerencia}")
    if val_cresc.alerta_base:
        lines.append(f"• ⚠ Alerta Ano-Base: {val_cresc.alerta_base}")
    return lines


def _format_guardrails_lines(guardrails: GuardrailReport) -> list[str]:
    """Formata ajustes aplicados e alertas metodológicos de guardrails."""
    return [
        *(f"• Ajuste de Guardrail ({a.campo}): {a.valor_informado} -> {a.valor_aplicado} ({a.motivo})" for a in guardrails.ajustes),
        *(f"• ⚠ ALERTA METODOLÓGICO: {w}" for w in guardrails.alertas),
    ]


def _format_quasi_debt_lines(div: QuasiDebtResult) -> list[str]:
    """Formata dívida líquida e ajustes de quase-dívida preservando o Modo Cego."""
    lines = [f"• Dívida Financeira Líquida: {_fmt_mi(div.divida_financeira_liquida)}"]
    if not div.usa_cenario_ajustado:
        return lines
    if div.passivos_contingentes_bruto > 0:
        beneficio = max(0.0, div.passivos_contingentes_bruto - div.passivos_contingentes_liquidos)
        aliquota = beneficio / div.passivos_contingentes_bruto * 100.0
        lines.append(
            f"• Passivos Contingentes (Bruto): {_fmt_mi(div.passivos_contingentes_bruto)} "
            f"(Líquido c/ Benefício Fiscal Efetivo de {aliquota:.1f}%: {_fmt_mi(div.passivos_contingentes_liquidos)})"
        )
    if div.passivos_regulatorios < 0:
        lines.append(f"• Ativo Regulatório Líquido: {_fmt_mi(abs(div.passivos_regulatorios))}")
    elif div.passivos_regulatorios > 0:
        lines.append(f"• Passivo Regulatório: {_fmt_mi(div.passivos_regulatorios)}")
    if div.outros_passivos_nao_dedutiveis != 0:
        lines.append(f"• Outros Passivos Não-Dedutíveis: {_fmt_mi(div.outros_passivos_nao_dedutiveis)}")
    lines.append(f"• Dívida Total Ajustada: {_fmt_mi(div.divida_total_ajustada)}")
    return lines


def _format_blind_dcf(result: ValuationResult, det: DCFDetails) -> list[str]:
    """Formata parâmetros de entrada e dívida do modelo DCF sem revelar EV/Equity."""
    taxas = [p.crescimento_pct for p in result.projecoes]
    lines = [
        f"• Fluxo Livre Inicial (FCFF): {_fmt_mi(det.fclf_inicial_efetivo)}",
        f"• WACC Nominal: {result.taxa_desconto_efetiva:.2f}% a.a.",
        f"• Trajetória de Crescimento ({len(taxas)} anos): {taxas}",
        f"• Crescimento Perpétuo (g_perp): {result.cresc_perp_efetivo:.2f}% a.a.",
        "• Enterprise Value & Equity Value: [Preservado no JSON para Modo Cego]",
        *_format_quasi_debt_lines(det.divida),
    ]
    return [*lines, *_format_growth_validation_lines(result.growth_validation)] if result.growth_validation else lines


def _format_blind_model_lines(result: ValuationResult) -> list[str]:
    """Despacha a formatação cega de detalhes específicos por tipo de modelo."""
    det = result.detalhes
    if isinstance(det, DCFDetails):
        return _format_blind_dcf(result, det)
    if isinstance(det, FinancialsDetails):
        lines = [
            f"• VPA (Valor Patrimonial por Ação): R$ {det.vpa:,.2f}",
            f"• ROE Sustentável Adotado: {det.roe_adotado_pct:.2f}% a.a.",
            f"• Custo do Capital Próprio (Ke): {det.ke_adotado_pct:.2f}% a.a.",
            f"• Crescimento Perpétuo (g_perp): {result.cresc_perp_efetivo:.2f}% a.a.",
            f"• Spread de Desconto Perpétuo (Ke - g): {det.spread_ke_g_pct:.2f}%",
            "• P/VP e P/L Justos Teóricos derivados: [Preservado no JSON para Modo Cego]",
            f"• Payout Sustentável: {det.payout_sustentavel_pct:.1f}%",
            f"• DPA Base Projetado: R$ {det.dpa_ano_base:.4f}",
        ]
        if len(result.projecoes) > 1:
            taxas_ddm = [p.crescimento_pct for p in result.projecoes]
            lines.append(f"• Trajetória DDM Multiestágio (Anos 1 a {len(taxas_ddm)}): {taxas_ddm}")
        return lines
    if isinstance(det, HoldingDetails):
        lines = [
            f"• Participações Societárias Avaliadas no SOTP: {len(det.participacoes)} investida(s)",
            "• Soma das Partes (NAV Bruto Mercado e Intrínseco): [Preservado no JSON para Modo Cego]",
            f"• Dívida Líquida Própria da Holding: {_fmt_mi(det.divida_liquida_holding_mi)}",
        ]
        if det.vp_despesas_adm_holding_mi > 0:
            lines.append(f"• VP Despesas Administrativas da Holding: {_fmt_mi(det.vp_despesas_adm_holding_mi)}")
        return [
            *lines,
            f"• Desconto de Holding Adotado: {det.desconto_holding_adotado_pct:.1f}%",
            f"• DPA Estimado da Holding: R$ {det.dpa_holding_projetado:.4f}",
        ]
    if isinstance(det, SaudeDetails):
        return [
            f"• Receita Líquida (Contraprestações): {_fmt_mi(det.receita_liquida_mi)}",
            f"• Sinistralidade Médica (MLR): {det.sinistralidade_mlr_pct:.2f}%",
            f"• Custo do Capital Próprio (Ke): {result.taxa_desconto_efetiva:.2f}% a.a.",
            f"• Retenção para Margem de Solvência ANS: {_fmt_mi(det.retencao_reserva_solvencia_ans_mi)}",
            f"• DPA Base Projetado: R$ {det.dpa_ano_base:.4f}",
        ]
    return []


def format_blind_dossier(result: ValuationResult, output_path: str | Path) -> str:
    """Formata o dossiê resumido do valuation registrado garantindo 100% de sigilo no Modo Cego.

    Preços Justos, Preços Tetos, EV, Equity Value, NAV, múltiplos justos, yields a preço justo e
    Tetos Bazin NUNCA são exibidos no dossiê textual, permanecendo exclusivamente no JSON.
    """
    ticker = result.ticker.strip().upper()
    lines = _banner(f" VALUATION REGISTRADO: {ticker} ({result.detalhes.modelo_utilizado})", leading_blank=True)
    lines.extend(_format_blind_model_lines(result))
    lines.extend(_format_guardrails_lines(result.guardrails))
    lines.extend([
        f"• Base Acionária: {result.num_acoes:,.2f} Mi ações/Units",
        f"• Margem de Segurança Aplicada: {result.margem_seguranca:.1f}%",
    ])
    if result.bazin is not None:
        lines.append(f"• Métrica Bazin: DPA projetado de R$ {result.bazin.dpa_projetado:.2f} (Tetos Bazin 6% e 8% no JSON)")
    lines.extend([
        f"• Arquivo JSON salvo com sucesso em: {output_path}",
        "  [Preço Justo, Preço Teto e Tetos Bazin preservados no JSON para revelação na Calculadora]",
        "=" * 65 + "\n",
    ])
    return "\n".join(lines)


def format_validation_report(report: ValidationOnlyResult) -> str:
    """Formata o relatório de pré-validação (Fase 3 / Modo Cego) sem preços ou múltiplos."""
    lines = _banner(f" VALIDAÇÃO PRÉ-CÁLCULO (MODO CEGO): {report.ticker} ({report.modelo})")
    lines.append(f"• Auditoria Temporal: Ano-Base {report.audit.ano_base} | {report.audit.trimestre_itr}T")
    for label, val in (
        ("Empresa", report.audit.empresa),
        ("Setor", report.audit.setor),
        ("Fonte de Evidência", report.audit.fonte_evidencia),
        ("Justificativa", report.audit.justificativa),
    ):
        if val:
            lines.append(f"• {label}: {val}")

    norm_lines = [f"• {k}: {v}" for k, v in report.resumo_normalizacao.items() if k not in _FORBIDDEN_VALIDATION_KEYS]
    sections = [
        ("Resumo de Normalização", norm_lines),
        ("Guardrails Aplicados", _format_guardrails_lines(report.guardrails)),
        ("Validação de Crescimento", _format_growth_validation_lines(report.growth_validation) if report.growth_validation else []),
    ]
    for title, sec_lines in sections:
        if sec_lines:
            lines.extend([f"\n### {title}", *sec_lines])

    lines.extend([
        "\n[Modo Cego: Nenhum Preço Justo, Preço Teto, EV, Equity, NAV ou múltiplo calculado na etapa de validação]",
        "=" * 65,
    ])
    return "\n".join(lines)


def _format_pct_ded_suffix(
    bp_active: BalanceSheetSnapshot, bp_dfp: BalanceSheetSnapshot | None, include_divida_hint: bool
) -> str:
    """Formata o detalhamento de dedutibilidade das provisões CPC 25."""
    pct_ded = bp_active.pct_contingencia_dedutivel_cvm
    if pct_ded is None and bp_dfp is not None:
        pct_ded = bp_dfp.pct_contingencia_dedutivel_cvm
    if pct_ded is None:
        return ""
    trab = bp_active.provisoes_trabalhistas_civeis_mi or (bp_dfp.provisoes_trabalhistas_civeis_mi if bp_dfp else 0.0)
    fiscal = bp_active.provisoes_fiscais_mi or (bp_dfp.provisoes_fiscais_mi if bp_dfp else 0.0)
    hint = f" | **Sugestão `divida.pct_contingencia_dedutivel`: `{pct_ded:.2f}%`**" if include_divida_hint else ""
    return f"{hint} (Trab/Cível: `{_fmt_mi(trab)}` vs Fiscal: `{_fmt_mi(fiscal)}`)"


def _format_holding_individual_line(ctrl_ind: IndividualHoldingSnapshot) -> str:
    """Formata os indicadores da controladora individual para avaliação SOTP."""
    return (
        "- **Visão Controladora Individual (Para SOTP Holdings)**: "
        f"Dívida Líquida Holding (`divida_liquida_holding`) = **`{_fmt_mi(ctrl_ind.divida_liquida_ex_ifrs16_mi)}`** "
        f"(Bruta: `{_fmt_mi(ctrl_ind.divida_bruta_ex_ifrs16_mi)}` | Caixa: `{_fmt_mi(ctrl_ind.caixa_total_liquidez_mi)}`) | "
        f"Desp. Gerais & Adm. Anual (`despesas_adm_holding`) = `{_fmt_mi(ctrl_ind.despesas_gerais_adm_anual_dfp_mi)}` | "
        f"Dividendos/JCP Recebidos Controladora (`dividendos_jcp_recebidos_anual_dfp_mi`) = `{_fmt_mi(ctrl_ind.dividendos_jcp_recebidos_anual_dfp_mi)}`"
    )


def _format_regulatory_line(bp: BalanceSheetSnapshot, label_suffix: str = "") -> str:
    """Formata a linha de passivo/ativo regulatório setorial líquido."""
    return (
        f"- **Passivo Regulatório / Setorial Líquido{label_suffix}**: `{_fmt_mi(bp.passivo_regulatorio_liquido_mi)}` "
        f"(Passivo: `{_fmt_mi(bp.passivo_regulatorio_bruto_mi)}` | Ativo: `{_fmt_mi(bp.ativo_regulatorio_bruto_mi)}`)"
    )


def _format_equity_and_vpa_lines(
    bp_active: BalanceSheetSnapshot, bp_dfp: BalanceSheetSnapshot | None, include_net_debt_ref: bool
) -> list[str]:
    """Formata PL Controlador, VPA e linha opcional de referência DFP."""
    lines = [
        f"- **Patrimônio Líquido Controlador**: `{_fmt_mi(bp_active.patrimonio_liquido_controlador_mi)}` "
        f"(Consolidado: `{_fmt_mi(bp_active.patrimonio_liquido_consolidado_mi)}` | Minoritários: `{_fmt_mi(bp_active.participacao_nao_controladores_mi)}`)",
        f"- **VPA Controlador (`vpa`)**: **`R$ {bp_active.vpa_controlador_rs:.4f}`**",
    ]
    if bp_dfp is not None and bp_dfp.dt_refer != bp_active.dt_refer:
        debt_part = f", Dív. Líq. Ex-IFRS16 = `{_fmt_mi(bp_dfp.divida_liquida_ex_ifrs16_mi)}`" if include_net_debt_ref else ""
        lines.append(
            f"  *(Ref. DFP {bp_dfp.dt_refer}: PL Controlador = `{_fmt_mi(bp_dfp.patrimonio_liquido_controlador_mi)}`, "
            f"VPA = `R$ {bp_dfp.vpa_controlador_rs:.4f}`{debt_part})*"
        )
    return lines


def _format_dcf_debt_lines(bp_active: BalanceSheetSnapshot, bp_dfp: BalanceSheetSnapshot | None) -> list[str]:
    """Formata dívida bruta, IFRS 16, dívida líquida e quase-dívida para DCF."""
    pct_ded_str = _format_pct_ded_suffix(bp_active, bp_dfp, include_divida_hint=True)
    return [
        f"- **Dívida Bruta Financeira (Ex-IFRS 16)**: `{_fmt_mi(bp_active.divida_bruta_ex_ifrs16_mi)}` "
        f"(CP: `{_fmt_mi(bp_active.divida_cp_ex_ifrs16_mi)}` | LP: `{_fmt_mi(bp_active.divida_lp_ex_ifrs16_mi)}`)",
        f"- **Passivo de Arrendamento (IFRS 16)**: `{_fmt_mi(bp_active.passivo_arrendamento_ifrs16_total_mi)}` "
        f"(CP: `{_fmt_mi(bp_active.passivo_arrendamento_ifrs16_cp_mi)}` | LP: `{_fmt_mi(bp_active.passivo_arrendamento_ifrs16_lp_mi)}`)",
        "- **DÍVIDA LÍQUIDA EX-IFRS 16 (`divida.divida_financeira_liquida` com `telecom.ifrs16_expurgado: true`)**: "
        f"**`{_fmt_mi(bp_active.divida_liquida_ex_ifrs16_mi)}`**",
        f"- **DÍVIDA LÍQUIDA COM IFRS 16 (`divida.divida_financeira_liquida` padrão)**: **`{_fmt_mi(bp_active.divida_liquida_com_ifrs16_mi)}`**",
        f"- **Provisões Fiscais, Trabalhistas e Cíveis (`divida.passivos_contingentes` CPC 25)**: `{_fmt_mi(bp_active.provisoes_contingencias_cpc25_mi)}`{pct_ded_str}",
        "- **Passivo Atuarial / Previdenciário (Bruto CVM — `divida.outros_passivos` não aplica escudo fiscal "
        f"automático; informar líquido de IR se dedutível)**: `{_fmt_mi(bp_active.passivo_atuarial_previdencia_mi)}`",
        _format_regulatory_line(bp_active, " (`divida.passivos_regulatorios`)"),
    ]


def _format_balance_sheet_section(dossier: CvmAccountingDossier, model_type: ModelType) -> list[str]:
    """Formata a Seção 2 do dossiê CVM adaptada ao modelo de valuation."""
    bp_active = dossier.balanco_itr_recente or dossier.balanco_dfp_anual
    bp_dfp, ctrl_ind = dossier.balanco_dfp_anual, dossier.controladora_individual
    lines = ["\n### 2. BALANÇO PATRIMONIAL E ESTRUTURA DE CAPITAL (R$ Milhões)"]
    if bp_active is None:
        if model_type == "sotp_holding" and ctrl_ind is not None:
            return [*lines, _format_holding_individual_line(ctrl_ind)]
        return [*lines, "- *Balanço patrimonial não localizado no arquivo CVM.*"]

    lines.append(f"- **Data-Base Mais Recente**: `{bp_active.dt_refer}` (Escopo: `{bp_active.escopo.upper()}`)")
    if model_type == "sotp_holding" and ctrl_ind is not None:
        lines.append(_format_holding_individual_line(ctrl_ind))
    lines.append(
        f"- **Caixa e Liquidez Imediata**: `{_fmt_mi(bp_active.caixa_total_liquidez_mi)}` "
        f"(Caixa: `{_fmt_mi(bp_active.caixa_e_equivalentes_mi)}` + Aplic. CP: `{_fmt_mi(bp_active.aplicacoes_financeiras_cp_mi)}`)"
    )

    if model_type == "dcf_fcff":
        lines.extend(_format_dcf_debt_lines(bp_active, bp_dfp))
    elif model_type in ("gordon_ddm", "saude_ans"):
        if bp_active.provisoes_contingencias_cpc25_mi != 0:
            pct_str = _format_pct_ded_suffix(bp_active, bp_dfp, include_divida_hint=False)
            lines.append(f"- **Provisões CPC 25**: `{_fmt_mi(bp_active.provisoes_contingencias_cpc25_mi)}`{pct_str}")
        if model_type == "saude_ans" and any(
            v != 0 for v in (bp_active.passivo_regulatorio_liquido_mi, bp_active.passivo_regulatorio_bruto_mi, bp_active.ativo_regulatorio_bruto_mi)
        ):
            lines.append(_format_regulatory_line(bp_active))

    lines.extend(_format_equity_and_vpa_lines(bp_active, bp_dfp, include_net_debt_ref=(model_type == "dcf_fcff")))
    if model_type == "dcf_fcff" and ctrl_ind is not None and bp_active.escopo == "con":
        lines.append(_format_holding_individual_line(ctrl_ind))
    return lines


def _balance_sheet_alerts(dossier: CvmAccountingDossier) -> list[str]:
    """Verifica ausência, sinal não-positivo ou salto >100% no PL do balanço."""
    bp_active, bp_itr, bp_dfp = (
        dossier.balanco_itr_recente or dossier.balanco_dfp_anual, dossier.balanco_itr_recente, dossier.balanco_dfp_anual,
    )
    if bp_active is None:
        return ["Balanço Patrimonial (ITR e DFP) ausente no dossiê CVM."]
    alerts: list[str] = []
    if bp_active.patrimonio_liquido_controlador_mi <= 0 or bp_active.vpa_controlador_rs <= 0:
        alerts.append(
            f"Patrimônio Líquido Controlador (`{_fmt_mi(bp_active.patrimonio_liquido_controlador_mi)}`) "
            f"ou VPA (`R$ {bp_active.vpa_controlador_rs:.4f}`) não positivo em `{bp_active.dt_refer}`."
        )
    if bp_itr is not None and bp_dfp is not None and bp_dfp.dt_refer != bp_itr.dt_refer:
        jump = _pct_jump(bp_dfp.patrimonio_liquido_controlador_mi, bp_itr.patrimonio_liquido_controlador_mi)
        if jump is not None and abs(jump) > 100.0:
            alerts.append(
                f"Variação estrutural relevante de PL Controlador ({jump:+.1f}% entre DFP "
                f"`{bp_dfp.dt_refer}` e ITR `{bp_itr.dt_refer}`) — verificar possível M&A ou reorganização."
            )
    return alerts


def _implied_pl_jump_alerts(hist: dict[str, PeriodFinancials], sorted_keys: list[str]) -> list[str]:
    """Detecta saltos >100% YoY de PL implícito quando o ROE contábil está disponível."""
    implied = [
        (hist[k].periodo, hist[k].lucro_liquido_controlador_mi / (hist[k].roe_contabil_pct / 100.0))
        for k in sorted_keys if hist[k].roe_contabil_pct and hist[k].lucro_liquido_controlador_mi != 0
    ]
    return [
        f"Salto estrutural YoY de PL implícito ({yoy:+.1f}% entre `{p_prev}` e `{p_curr}`) — verificar possível M&A ou reorganização societária."
        for (p_prev, v_prev), (p_curr, v_curr) in zip(implied, implied[1:])
        if (yoy := _pct_jump(v_prev, v_curr)) is not None and abs(yoy) > 100.0
    ]


def _model_quality_alerts(dossier: CvmAccountingDossier, latest: PeriodFinancials, model_type: ModelType) -> list[str]:
    """Executa verificações declarativas de campos críticos zerados/ausentes por modelo."""
    alerts = [tpl.format(p=latest.periodo) for attr, tpl in _LATEST_ZERO_CHECKS[model_type] if getattr(latest, attr) == 0.0]
    if model_type == "dcf_fcff" and not dossier.resumo_series_dcf.anos:
        alerts.append("Vetores históricos de FCFF (`resumo_series_dcf`) vazios.")
    elif model_type == "gordon_ddm" and latest.receita_liquida_mi == 0.0 and latest.equivalencia_patrimonial_mi == 0.0:
        alerts.append(f"Receita Líquida e Equivalência Patrimonial zeradas (`0.00`) em `{latest.periodo}` — verificar DRE/MEP no release.")
    elif model_type == "sotp_holding":
        ctrl_ind = dossier.controladora_individual
        if ctrl_ind is None:
            alerts.append("Visão Controladora Individual ausente (dívida e G&A da holding indisponíveis via CVM).")
        else:
            if ctrl_ind.despesas_gerais_adm_anual_dfp_mi == 0.0:
                alerts.append("Despesas Gerais & Adm. da Controladora Individual zeradas (`0.00`) — verificar G&A no release.")
            if ctrl_ind.dividendos_jcp_recebidos_anual_dfp_mi == 0.0:
                alerts.append("Dividendos/JCP recebidos pela Controladora Individual zerados (`0.00`).")
    return alerts


def _detect_data_quality_alerts(dossier: CvmAccountingDossier, model_type: ModelType) -> list[str]:
    """Detecta anomalias objetivas nos dados contábeis extraídos da CVM."""
    alerts: list[str] = []
    if dossier.capital_social is None or dossier.capital_social.acoes_ex_tesouraria_mi <= 0:
        alerts.append("Capital Social ausente ou total de ações ex-tesouraria <= 0 (`num_acoes` indisponível).")
    alerts.extend(_balance_sheet_alerts(dossier))

    hist = dossier.historico_anual
    sorted_keys = sorted(hist.keys())
    alerts.extend(_implied_pl_jump_alerts(hist, sorted_keys))

    periods = [hist[k] for k in sorted_keys] + ([dossier.itr_acumulado_ytd] if dossier.itr_acumulado_ytd else [])
    neg_da = [f"{p.periodo} ({_fmt_mi(p.depreciacao_amortizacao_mi)})" for p in periods if p.depreciacao_amortizacao_mi < 0]
    if neg_da:
        alerts.append(f"Depreciação & Amortização negativa em {', '.join(neg_da)} — verificar sinal/estorno na DFC CVM.")
    if not hist:
        return [*alerts, "Série histórica anual (DRE/DFC) ausente no dossiê CVM."]
    latest = hist[sorted_keys[-1]]
    if latest.roe_contabil_pct is None:
        alerts.append(f"ROE Contábil indisponível (`None`) no exercício `{latest.periodo}`.")
    return [*alerts, *_model_quality_alerts(dossier, latest, model_type)]


def _format_capital_section(dossier: CvmAccountingDossier) -> list[str]:
    """Formata a Seção 1 com composição do capital social ex-tesouraria."""
    lines = ["\n### 1. COMPOSIÇÃO DO CAPITAL SOCIAL (EX-TESOURARIA)"]
    cap = dossier.capital_social
    if cap is None:
        return [*lines, "- *Composição do capital não localizada no arquivo CVM.*"]
    return [
        *lines,
        f"- **Data de Referência**: `{cap.dt_refer}` (Versão {cap.versao})",
        f"- **Ações ON Ex-Tesouraria**: `{cap.acoes_on_ex_tesouraria_mi:.4f} Mi` (Emitidas: `{cap.acoes_on_total_mi:.4f} Mi`)",
        f"- **Ações PN Ex-Tesouraria**: `{cap.acoes_pn_ex_tesouraria_mi:.4f} Mi` (Emitidas: `{cap.acoes_pn_total_mi:.4f} Mi`)",
        f"- **TOTAL DE AÇÕES EX-TESOURARIA (`num_acoes` / `num_acoes_holding`)**: **`{cap.acoes_ex_tesouraria_mi:.4f}`** "
        f"milhões (Tesouraria: `{cap.acoes_tesouraria_mi:.4f} Mi`)",
    ]


def _format_history_table(dossier: CvmAccountingDossier, model_type: ModelType) -> list[str]:
    """Formata a Seção 3 com a série histórica DRE/DFC filtrada pelo modelo."""
    cols = list(dossier.historico_anual.keys())
    periods = [dossier.historico_anual[k] for k in cols]
    if dossier.itr_acumulado_ytd is not None:
        cols.append(dossier.itr_acumulado_ytd.periodo)
        periods.append(dossier.itr_acumulado_ytd)
    if not periods:
        return []
    rows: list[list[str]] = []
    for key in _METRICS_BY_MODEL[model_type]:
        label, attr = _METRIC_DEFS[key]
        rows.append([label, *(_fmt_cell(getattr(p, attr)) for p in periods)])
    return ["\n### 3. SÉRIE HISTÓRICA DRE & DFC (R$ Milhões)", *_render_table(["Indicador Contábil", *cols], rows)]


def format_cvm_markdown(dossier: CvmAccountingDossier) -> str:
    """Formata CvmAccountingDossier em Markdown adaptado ao modelo para a Fase 1."""
    model_type = route_company(dossier.ticker).modelo_recomendado
    lines = _banner(
        f" DOSSIÊ CONTÁBIL CVM (DADOS ABERTOS OFICIAIS) — {dossier.ticker} ({dossier.denom_cia or ''})",
        f" Código CVM: {dossier.cd_cvm} | CNPJ: {dossier.cnpj_cia or 'N/D'} | Escala Normalizada: R$ Milhões",
        width=80,
    )
    lines.extend(_format_capital_section(dossier))
    lines.extend(_format_balance_sheet_section(dossier, model_type))
    lines.extend(_format_history_table(dossier, model_type))

    res_dcf = dossier.resumo_series_dcf
    if model_type == "dcf_fcff" and res_dcf.anos:
        f_com = json.dumps([round(v, 2) for v in res_dcf.historico_fcff_com_ifrs16_mi])
        f_ex = json.dumps([round(v, 2) for v in res_dcf.historico_fcff_ex_ifrs16_mi])
        lines.extend([
            "\n### 4. VETORES HISTÓRICOS PRONTOS PARA O JSON SPEC (`growth_context.historico_fcf` e `growth_context.cagr_historico`)",
            f"- **Padrão (Com IFRS 16 na Dívida)**: `\"historico_fcf\": {f_com}`, `\"cagr_historico\": {json.dumps(res_dcf.cagr_fcff_com_ifrs16_pct)}`",
            f"- **Telecom/Varejo (`telecom.ifrs16_expurgado: true`)**: `\"historico_fcf\": {f_ex}`, `\"cagr_historico\": {json.dumps(res_dcf.cagr_fcff_ex_ifrs16_pct)}`",
        ])

    alerts = _detect_data_quality_alerts(dossier, model_type)
    if alerts:
        lines.append("\n### Alertas de Qualidade de Dados")
        lines.extend(f"- ⚠ {alert}" for alert in alerts)
    return "\n".join(lines)


def format_pdf_slices_markdown(dossier: PdfDossier) -> str:
    """Formata os recortes cirúrgicos de PdfDossier em Markdown conciso para o agente."""
    lines = _banner(f" EXTRAÇÃO CIRÚRGICA DE PDFs LOCAIS (`reports/`) — {dossier.ticker}", width=80)
    if not dossier.documents:
        lines.append(
            "\n- *Nenhum PDF correspondente ao ticker foi encontrado em `reports/`.*\n"
            "  *(Dica: Os dados contábeis societários já foram integralmente extraídos via CVM acima. "
            "Caso deseje indicadores gerenciais não-contábeis como EBITDA-AL ou Guidance, adicione o Release de Resultados em `reports/`)*."
        )
        return "\n".join(lines)

    lines.append(f"\nForam localizados **{len(dossier.documents)} arquivo(s) PDF** para `{dossier.ticker}`:")
    lines.extend(
        f"- `{d.filename}` (Tipo: **{d.doc_kind}** | Total: {d.total_pages} págs. | Recortadas cirurgicamente: **{d.sliced_pages_count} págs.**)"
        for d in dossier.documents
    )
    for d in dossier.documents:
        lines.extend([
            "\n" + "-" * 80,
            f"### 📄 {d.filename} ({d.doc_kind} — {d.sliced_pages_count}/{d.total_pages} páginas extraídas)",
            "-" * 80,
        ])
        if not d.slices:
            lines.append("- *Nenhuma seção gerencial/nota crítica adicional destacada neste documento.*")
            continue
        for sl in d.slices:
            lines.extend([f"\n#### [Página {sl.pagina}] {' | '.join(sl.topicos)}", "```text", sl.trecho, "```"])
    return "\n".join(lines)
