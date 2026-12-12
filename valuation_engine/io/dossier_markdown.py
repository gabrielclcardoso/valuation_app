"""Formatação de dossiês em texto/Markdown preservando estritamente o Modo Cego (Blind Valuation)."""

import json
from pathlib import Path

from valuation_engine.routing.router import route_company
from valuation_engine.schemas.common import GuardrailReport, ModelType
from valuation_engine.schemas.ingestion import (
    BalanceSheetSnapshot,
    CvmAccountingDossier,
    IndividualHoldingSnapshot,
    PdfDossier,
    PeriodFinancials,
)
from valuation_engine.schemas.outputs import (
    DCFDetails,
    FinancialsDetails,
    GrowthValidationResult,
    HoldingDetails,
    SaudeDetails,
    ValidationOnlyResult,
    ValuationResult,
)


def _format_growth_validation_lines(val_cresc: GrowthValidationResult) -> list[str]:
    lines: list[str] = []
    if val_cresc.cagr_historico_pct is not None:
        cagr_txt = f"• Âncora Histórica (FCFF): CAGR de {val_cresc.cagr_historico_pct:.2f}% a.a."
        if val_cresc.media_historica_fcf is not None and val_cresc.desvio_ano_base_pct is not None:
            cagr_txt += (
                f" (Média: R$ {val_cresc.media_historica_fcf:,.2f} Mi | "
                f"Desvio ano-base: {val_cresc.desvio_ano_base_pct:+.1f}%)"
            )
        lines.append(cagr_txt)
    if val_cresc.market_share_dinamica:
        ms_txt = f"• Dinâmica de Market Share: {val_cresc.market_share_dinamica.upper()}"
        if val_cresc.analise_competitiva:
            ms_txt += f" ({val_cresc.analise_competitiva})"
        lines.append(ms_txt)
    if val_cresc.decomposicao_g1 is not None:
        dec = val_cresc.decomposicao_g1
        lines.append(
            f"• Decomposição da Taxa g1 ({dec.g1_adotado:.2f}%): "
            f"IPCA ({dec.ipca:.2f}%) + Volume Setor ({dec.volume_setor:.2f}%) + "
            f"Share/Pricing ({dec.market_share_pricing:.2f}%)"
        )
    if val_cresc.mensagem_coerencia:
        prefix = "✓" if val_cresc.status_coerencia == "coerente" else "⚠"
        lines.append(f"• {prefix} Coerência de Crescimento: {val_cresc.mensagem_coerencia}")
    if val_cresc.alerta_base:
        lines.append(f"• ⚠ Alerta Ano-Base: {val_cresc.alerta_base}")
    return lines


def _format_guardrails_lines(guardrails: GuardrailReport) -> list[str]:
    lines: list[str] = []
    for aj in guardrails.ajustes:
        lines.append(
            f"• Ajuste de Guardrail ({aj.campo}): {aj.valor_informado} -> {aj.valor_aplicado} ({aj.motivo})"
        )
    for aviso in guardrails.alertas:
        lines.append(f"• ⚠ ALERTA METODOLÓGICO: {aviso}")
    return lines


def format_blind_dossier(result: ValuationResult, output_path: str | Path) -> str:
    """Formata o dossiê resumido do valuation registrado garantindo 100% de sigilo no Modo Cego.

    Preços Justos, Preços Tetos, EV, Equity Value, NAV, múltiplos justos, yields a preço justo e
    Tetos Bazin NUNCA são exibidos no dossiê textual, permanecendo exclusivamente no JSON.
    """
    ticker = result.ticker.strip().upper()
    detalhes = result.detalhes
    lines: list[str] = [
        "",
        "=" * 65,
        f" VALUATION REGISTRADO: {ticker} ({detalhes.modelo_utilizado})",
        "=" * 65,
    ]

    if isinstance(detalhes, DCFDetails):
        lines.append(f"• Fluxo Livre Inicial (FCFF): R$ {detalhes.fclf_inicial_efetivo:,.2f} Mi")
        lines.append(f"• WACC Nominal: {result.taxa_desconto_efetiva:.2f}% a.a.")
        taxas = [p.crescimento_pct for p in result.projecoes]
        lines.append(f"• Trajetória de Crescimento ({len(taxas)} anos): {taxas}")
        lines.append(f"• Crescimento Perpétuo (g_perp): {result.cresc_perp_efetivo:.2f}% a.a.")
        lines.append("• Enterprise Value & Equity Value: [Preservado no JSON para Modo Cego]")

        div = detalhes.divida
        lines.append(f"• Dívida Financeira Líquida: R$ {div.divida_financeira_liquida:,.2f} Mi")
        if div.usa_cenario_ajustado:
            if div.passivos_contingentes_bruto > 0:
                contingentes_beneficio_mi = max(
                    0.0, div.passivos_contingentes_bruto - div.passivos_contingentes_liquidos
                )
                aliquota_efetiva = contingentes_beneficio_mi / div.passivos_contingentes_bruto * 100.0
                lines.append(
                    f"• Passivos Contingentes (Bruto): R$ {div.passivos_contingentes_bruto:,.2f} Mi "
                    f"(Líquido c/ Benefício Fiscal Efetivo de {aliquota_efetiva:.1f}%: "
                    f"R$ {div.passivos_contingentes_liquidos:,.2f} Mi)"
                )
            if div.passivos_regulatorios != 0:
                if div.passivos_regulatorios < 0:
                    lines.append(f"• Ativo Regulatório Líquido: R$ {abs(div.passivos_regulatorios):,.2f} Mi")
                else:
                    lines.append(f"• Passivo Regulatório: R$ {div.passivos_regulatorios:,.2f} Mi")
            if div.outros_passivos_nao_dedutiveis != 0:
                lines.append(f"• Outros Passivos Não-Dedutíveis: R$ {div.outros_passivos_nao_dedutiveis:,.2f} Mi")
            lines.append(f"• Dívida Total Ajustada: R$ {div.divida_total_ajustada:,.2f} Mi")

        if result.growth_validation is not None:
            lines.extend(_format_growth_validation_lines(result.growth_validation))

    elif isinstance(detalhes, FinancialsDetails):
        lines.append(f"• VPA (Valor Patrimonial por Ação): R$ {detalhes.vpa:,.2f}")
        lines.append(f"• ROE Sustentável Adotado: {detalhes.roe_adotado_pct:.2f}% a.a.")
        lines.append(f"• Custo do Capital Próprio (Ke): {detalhes.ke_adotado_pct:.2f}% a.a.")
        lines.append(f"• Crescimento Perpétuo (g_perp): {result.cresc_perp_efetivo:.2f}% a.a.")
        lines.append(f"• Spread de Desconto Perpétuo (Ke - g): {detalhes.spread_ke_g_pct:.2f}%")
        lines.append("• P/VP e P/L Justos Teóricos derivados: [Preservado no JSON para Modo Cego]")
        lines.append(f"• Payout Sustentável: {detalhes.payout_sustentavel_pct:.1f}%")
        lines.append(f"• DPA Base Projetado: R$ {detalhes.dpa_ano_base:.4f}")
        if len(result.projecoes) > 1:
            taxas_ddm = [p.crescimento_pct for p in result.projecoes]
            lines.append(f"• Trajetória DDM Multiestágio (Anos 1 a {len(taxas_ddm)}): {taxas_ddm}")

    elif isinstance(detalhes, HoldingDetails):
        lines.append(f"• Participações Societárias Avaliadas no SOTP: {len(detalhes.participacoes)} investida(s)")
        lines.append("• Soma das Partes (NAV Bruto Mercado e Intrínseco): [Preservado no JSON para Modo Cego]")
        lines.append(f"• Dívida Líquida Própria da Holding: R$ {detalhes.divida_liquida_holding_mi:,.2f} Mi")
        if detalhes.vp_despesas_adm_holding_mi > 0:
            lines.append(
                f"• VP Despesas Administrativas da Holding: R$ {detalhes.vp_despesas_adm_holding_mi:,.2f} Mi"
            )
        lines.append(f"• Desconto de Holding Adotado: {detalhes.desconto_holding_adotado_pct:.1f}%")
        lines.append(f"• DPA Estimado da Holding: R$ {detalhes.dpa_holding_projetado:.4f}")

    elif isinstance(detalhes, SaudeDetails):
        lines.append(f"• Receita Líquida (Contraprestações): R$ {detalhes.receita_liquida_mi:,.2f} Mi")
        lines.append(f"• Sinistralidade Médica (MLR): {detalhes.sinistralidade_mlr_pct:.2f}%")
        lines.append(f"• Custo do Capital Próprio (Ke): {result.taxa_desconto_efetiva:.2f}% a.a.")
        lines.append(
            f"• Retenção para Margem de Solvência ANS: R$ {detalhes.retencao_reserva_solvencia_ans_mi:,.2f} Mi"
        )
        lines.append(f"• DPA Base Projetado: R$ {detalhes.dpa_ano_base:.4f}")

    lines.extend(_format_guardrails_lines(result.guardrails))
    lines.append(f"• Base Acionária: {result.num_acoes:,.2f} Mi ações/Units")
    lines.append(f"• Margem de Segurança Aplicada: {result.margem_seguranca:.1f}%")

    if result.bazin is not None:
        lines.append(
            f"• Métrica Bazin: DPA projetado de R$ {result.bazin.dpa_projetado:.2f} (Tetos Bazin 6% e 8% no JSON)"
        )

    lines.append(f"• Arquivo JSON salvo com sucesso em: {output_path}")
    lines.append("  [Preço Justo, Preço Teto e Tetos Bazin preservados no JSON para revelação na Calculadora]")
    lines.append("=" * 65 + "\n")
    return "\n".join(lines)


_FORBIDDEN_VALIDATION_KEYS = frozenset(
    {
        "preco_justo",
        "preco_teto",
        "preco_justo_intrinseco",
        "valor_intrinseco_bruto_mi",
        "valor_mercado_bruto_mi",
        "total_intrinseco_bruto_mi",
        "total_mercado_bruto_mi",
        "nav_mercado_liquido_mi",
        "nav_intrinseco_liquido_mi",
        "enterprise_value",
        "equity_value",
        "p_vp_justo_gordon",
        "p_l_justo_implicito",
        "dividend_yield_justo_pct",
        "preco_teto_bazin_6pct",
        "preco_teto_bazin_8pct",
    }
)


def format_validation_report(report: ValidationOnlyResult) -> str:
    """Formata o relatório de pré-validação (Fase 3 / Modo Cego) sem preços ou múltiplos."""
    lines: list[str] = [
        "=" * 65,
        f" VALIDAÇÃO PRÉ-CÁLCULO (MODO CEGO): {report.ticker} ({report.modelo})",
        "=" * 65,
        f"• Auditoria Temporal: Ano-Base {report.audit.ano_base} | {report.audit.trimestre_itr}T",
    ]
    if report.audit.empresa:
        lines.append(f"• Empresa: {report.audit.empresa}")
    if report.audit.setor:
        lines.append(f"• Setor: {report.audit.setor}")
    if report.audit.fonte_evidencia:
        lines.append(f"• Fonte de Evidência: {report.audit.fonte_evidencia}")
    if report.audit.justificativa:
        lines.append(f"• Justificativa: {report.audit.justificativa}")

    if report.resumo_normalizacao:
        lines.append("\n### Resumo de Normalização")
        for key, val in report.resumo_normalizacao.items():
            if key in _FORBIDDEN_VALIDATION_KEYS:
                continue
            lines.append(f"• {key}: {val}")

    guardrail_lines = _format_guardrails_lines(report.guardrails)
    if guardrail_lines:
        lines.append("\n### Guardrails Aplicados")
        lines.extend(guardrail_lines)

    if report.growth_validation is not None:
        growth_lines = _format_growth_validation_lines(report.growth_validation)
        if growth_lines:
            lines.append("\n### Validação de Crescimento")
            lines.extend(growth_lines)

    lines.append("\n[Modo Cego: Nenhum Preço Justo, Preço Teto, EV, Equity, NAV ou múltiplo calculado na etapa de validação]")
    lines.append("=" * 65)
    return "\n".join(lines)


_DCF_METRICS: list[tuple[str, str]] = [
    ("Receita Líquida (`3.01`)", "receita_liquida_mi"),
    ("EBIT (`3.05`)", "ebit_mi"),
    ("Depreciação & Amortização (`DFC`)", "depreciacao_amortizacao_mi"),
    ("EBITDA Contábil Aprox. (`EBIT + D&A`)", "ebitda_contabil_aprox_mi"),
    ("Equivalência Patrimonial", "equivalencia_patrimonial_mi"),
    ("Resultado Financeiro Líquido", "resultado_financeiro_mi"),
    ("Lucro Líquido Controlador", "lucro_liquido_controlador_mi"),
    ("ROE Contábil (`LL / PL Controlador` %)", "roe_contabil_pct"),
    ("Fluxo de Caixa Operacional (`FCO 6.01`)", "fco_reportado_mi"),
    ("Juros Pagos no FCO (`6.01`)", "juros_pagos_fco_mi"),
    ("Juros Pagos no Financiamento (`6.03`)", "juros_pagos_financiamento_mi"),
    ("Juros de Arrendamento Pagos (IFRS 16)", "juros_arrendamento_pagos_mi"),
    ("Principal de Arrendamento Pago (IFRS 16)", "principal_arrendamento_pago_mi"),
    ("CapEx Caixa (`Imob + Intang + Contratual`)", "capex_imobilizado_intangivel_mi"),
    ("Dividendos e JCP Pagos (`6.03`)", "dividendos_jcp_pagos_mi"),
    ("Dividendos e JCP Recebidos", "dividendos_jcp_recebidos_mi"),
    ("**FCFF Contábil (Com IFRS 16 na Dívida)**", "fcff_contabil_com_ifrs16_mi"),
    ("**FCFF Contábil (Ex-IFRS 16 / Lease Deduzido)**", "fcff_contabil_ex_ifrs16_mi"),
]

_EARNINGS_DIVIDEND_METRICS: list[tuple[str, str]] = [
    ("Receita Líquida (`3.01`)", "receita_liquida_mi"),
    ("Equivalência Patrimonial", "equivalencia_patrimonial_mi"),
    ("EBIT (`3.05`)", "ebit_mi"),
    ("Resultado Financeiro Líquido", "resultado_financeiro_mi"),
    ("Lucro Líquido Controlador", "lucro_liquido_controlador_mi"),
    ("ROE Contábil (`LL / PL Controlador` %)", "roe_contabil_pct"),
    ("Dividendos e JCP Pagos (`6.03`)", "dividendos_jcp_pagos_mi"),
    ("Dividendos e JCP Recebidos", "dividendos_jcp_recebidos_mi"),
]

_SAUDE_METRICS: list[tuple[str, str]] = [
    ("Receita Líquida (`3.01`)", "receita_liquida_mi"),
    ("Resultado Bruto (`3.03`)", "resultado_bruto_mi"),
    ("EBIT (`3.05`)", "ebit_mi"),
    ("Resultado Financeiro Líquido", "resultado_financeiro_mi"),
    ("Lucro Líquido Controlador", "lucro_liquido_controlador_mi"),
    ("ROE Contábil (`LL / PL Controlador` %)", "roe_contabil_pct"),
    ("Dividendos e JCP Pagos (`6.03`)", "dividendos_jcp_pagos_mi"),
    ("Dividendos e JCP Recebidos", "dividendos_jcp_recebidos_mi"),
]

_METRICS_BY_MODEL: dict[ModelType, list[tuple[str, str]]] = {
    "dcf_fcff": _DCF_METRICS,
    "gordon_ddm": _EARNINGS_DIVIDEND_METRICS,
    "sotp_holding": _EARNINGS_DIVIDEND_METRICS,
    "saude_ans": _SAUDE_METRICS,
}


def _format_pct_ded_suffix(
    bp_active: BalanceSheetSnapshot,
    bp_dfp: BalanceSheetSnapshot | None,
    include_divida_hint: bool,
) -> str:
    """Formata o detalhamento de dedutibilidade das provisões CPC 25."""
    pct_ded = bp_active.pct_contingencia_dedutivel_cvm
    if pct_ded is None and bp_dfp is not None:
        pct_ded = bp_dfp.pct_contingencia_dedutivel_cvm
    if pct_ded is None:
        return ""
    trab_civel = (
        bp_active.provisoes_trabalhistas_civeis_mi
        if bp_active.provisoes_trabalhistas_civeis_mi
        else (bp_dfp.provisoes_trabalhistas_civeis_mi if bp_dfp is not None else 0.0)
    )
    fiscal = (
        bp_active.provisoes_fiscais_mi
        if bp_active.provisoes_fiscais_mi
        else (bp_dfp.provisoes_fiscais_mi if bp_dfp is not None else 0.0)
    )
    hint = f" | **Sugestão `divida.pct_contingencia_dedutivel`: `{pct_ded:.2f}%`**" if include_divida_hint else ""
    return f"{hint} (Trab/Cível: `R$ {trab_civel:,.2f} Mi` vs Fiscal: `R$ {fiscal:,.2f} Mi`)"


def _format_holding_individual_line(ctrl_ind: IndividualHoldingSnapshot) -> str:
    """Formata os indicadores da controladora individual para avaliação SOTP."""
    return (
        "- **Visão Controladora Individual (Para SOTP Holdings)**: "
        f"Dívida Líquida Holding (`divida_liquida_holding`) = **`R$ {ctrl_ind.divida_liquida_ex_ifrs16_mi:,.2f} Mi`** "
        f"(Bruta: `R$ {ctrl_ind.divida_bruta_ex_ifrs16_mi:,.2f} Mi` | "
        f"Caixa: `R$ {ctrl_ind.caixa_total_liquidez_mi:,.2f} Mi`) | "
        f"Desp. Gerais & Adm. Anual (`despesas_adm_holding`) = `R$ {ctrl_ind.despesas_gerais_adm_anual_dfp_mi:,.2f} Mi` | "
        f"Dividendos/JCP Recebidos Controladora (`dividendos_jcp_recebidos_anual_dfp_mi`) = "
        f"`R$ {ctrl_ind.dividendos_jcp_recebidos_anual_dfp_mi:,.2f} Mi`"
    )


def _format_equity_and_vpa_lines(
    bp_active: BalanceSheetSnapshot,
    bp_dfp: BalanceSheetSnapshot | None,
    include_net_debt_ref: bool,
) -> list[str]:
    """Formata PL Controlador, VPA e linha opcional de referência DFP."""
    lines = [
        f"- **Patrimônio Líquido Controlador**: `R$ {bp_active.patrimonio_liquido_controlador_mi:,.2f} Mi` "
        f"(Consolidado: `R$ {bp_active.patrimonio_liquido_consolidado_mi:,.2f} Mi` | "
        f"Minoritários: `R$ {bp_active.participacao_nao_controladores_mi:,.2f} Mi`)",
        f"- **VPA Controlador (`vpa`)**: **`R$ {bp_active.vpa_controlador_rs:.4f}`**",
    ]
    if bp_dfp is not None and bp_dfp.dt_refer != bp_active.dt_refer:
        debt_part = (
            f", Dív. Líq. Ex-IFRS16 = `R$ {bp_dfp.divida_liquida_ex_ifrs16_mi:,.2f} Mi`"
            if include_net_debt_ref
            else ""
        )
        lines.append(
            f"  *(Ref. DFP {bp_dfp.dt_refer}: PL Controlador = `R$ {bp_dfp.patrimonio_liquido_controlador_mi:,.2f} Mi`, "
            f"VPA = `R$ {bp_dfp.vpa_controlador_rs:.4f}`{debt_part})*"
        )
    return lines


def _format_balance_sheet_section(dossier: CvmAccountingDossier, model_type: ModelType) -> list[str]:
    """Formata a Seção 2 do dossiê CVM adaptada ao modelo de valuation."""
    bp_active = dossier.balanco_itr_recente or dossier.balanco_dfp_anual
    bp_dfp = dossier.balanco_dfp_anual
    ctrl_ind = dossier.controladora_individual
    lines = ["\n### 2. BALANÇO PATRIMONIAL E ESTRUTURA DE CAPITAL (R$ Milhões)"]

    if bp_active is None:
        if model_type == "sotp_holding" and ctrl_ind is not None:
            lines.append(_format_holding_individual_line(ctrl_ind))
        else:
            lines.append("- *Balanço patrimonial não localizado no arquivo CVM.*")
        return lines

    lines.append(f"- **Data-Base Mais Recente**: `{bp_active.dt_refer}` (Escopo: `{bp_active.escopo.upper()}`)")

    if model_type == "sotp_holding":
        if ctrl_ind is not None:
            lines.append(_format_holding_individual_line(ctrl_ind))
        lines.append(
            f"- **Caixa e Liquidez Imediata**: `R$ {bp_active.caixa_total_liquidez_mi:,.2f} Mi` "
            f"(Caixa: `R$ {bp_active.caixa_e_equivalentes_mi:,.2f} Mi` + "
            f"Aplic. CP: `R$ {bp_active.aplicacoes_financeiras_cp_mi:,.2f} Mi`)"
        )
        lines.extend(_format_equity_and_vpa_lines(bp_active, bp_dfp, include_net_debt_ref=False))
        return lines

    lines.append(
        f"- **Caixa e Liquidez Imediata**: `R$ {bp_active.caixa_total_liquidez_mi:,.2f} Mi` "
        f"(Caixa: `R$ {bp_active.caixa_e_equivalentes_mi:,.2f} Mi` + "
        f"Aplic. CP: `R$ {bp_active.aplicacoes_financeiras_cp_mi:,.2f} Mi`)"
    )

    if model_type in ("gordon_ddm", "saude_ans"):
        if bp_active.provisoes_contingencias_cpc25_mi != 0:
            pct_str = _format_pct_ded_suffix(bp_active, bp_dfp, include_divida_hint=False)
            lines.append(f"- **Provisões CPC 25**: `R$ {bp_active.provisoes_contingencias_cpc25_mi:,.2f} Mi`{pct_str}")
        if model_type == "saude_ans" and (
            bp_active.passivo_regulatorio_liquido_mi != 0
            or bp_active.passivo_regulatorio_bruto_mi != 0
            or bp_active.ativo_regulatorio_bruto_mi != 0
        ):
            lines.append(
                f"- **Passivo Regulatório / Setorial Líquido**: "
                f"`R$ {bp_active.passivo_regulatorio_liquido_mi:,.2f} Mi` "
                f"(Passivo: `R$ {bp_active.passivo_regulatorio_bruto_mi:,.2f} Mi` | "
                f"Ativo: `R$ {bp_active.ativo_regulatorio_bruto_mi:,.2f} Mi`)"
            )
        lines.extend(_format_equity_and_vpa_lines(bp_active, bp_dfp, include_net_debt_ref=False))
        return lines

    # dcf_fcff: mantém integralmente dívida, IFRS 16, quase-dívida e controladora individual
    lines.append(
        f"- **Dívida Bruta Financeira (Ex-IFRS 16)**: `R$ {bp_active.divida_bruta_ex_ifrs16_mi:,.2f} Mi` "
        f"(CP: `R$ {bp_active.divida_cp_ex_ifrs16_mi:,.2f} Mi` | "
        f"LP: `R$ {bp_active.divida_lp_ex_ifrs16_mi:,.2f} Mi`)"
    )
    lines.append(
        f"- **Passivo de Arrendamento (IFRS 16)**: `R$ {bp_active.passivo_arrendamento_ifrs16_total_mi:,.2f} Mi` "
        f"(CP: `R$ {bp_active.passivo_arrendamento_ifrs16_cp_mi:,.2f} Mi` | "
        f"LP: `R$ {bp_active.passivo_arrendamento_ifrs16_lp_mi:,.2f} Mi`)"
    )
    lines.append(
        "- **DÍVIDA LÍQUIDA EX-IFRS 16 (`divida.divida_financeira_liquida` com `telecom.ifrs16_expurgado: true`)**: "
        f"**`R$ {bp_active.divida_liquida_ex_ifrs16_mi:,.2f} Mi`**"
    )
    lines.append(
        "- **DÍVIDA LÍQUIDA COM IFRS 16 (`divida.divida_financeira_liquida` padrão)**: "
        f"**`R$ {bp_active.divida_liquida_com_ifrs16_mi:,.2f} Mi`**"
    )
    pct_ded_str = _format_pct_ded_suffix(bp_active, bp_dfp, include_divida_hint=True)
    lines.append(
        f"- **Provisões Fiscais, Trabalhistas e Cíveis (`divida.passivos_contingentes` CPC 25)**: "
        f"`R$ {bp_active.provisoes_contingencias_cpc25_mi:,.2f} Mi`{pct_ded_str}"
    )
    lines.append(
        f"- **Passivo Atuarial / Previdenciário (Bruto CVM — `divida.outros_passivos` não aplica escudo fiscal automático; informar líquido de IR se dedutível)**: "
        f"`R$ {bp_active.passivo_atuarial_previdencia_mi:,.2f} Mi`"
    )
    lines.append(
        f"- **Passivo Regulatório / Setorial Líquido (`divida.passivos_regulatorios`)**: "
        f"`R$ {bp_active.passivo_regulatorio_liquido_mi:,.2f} Mi` "
        f"(Passivo: `R$ {bp_active.passivo_regulatorio_bruto_mi:,.2f} Mi` | "
        f"Ativo: `R$ {bp_active.ativo_regulatorio_bruto_mi:,.2f} Mi`)"
    )
    lines.extend(_format_equity_and_vpa_lines(bp_active, bp_dfp, include_net_debt_ref=True))

    if ctrl_ind is not None and bp_active.escopo == "con":
        lines.append(_format_holding_individual_line(ctrl_ind))
    return lines


def _detect_data_quality_alerts(dossier: CvmAccountingDossier, model_type: ModelType) -> list[str]:
    """Detecta anomalias objetivas nos dados contábeis extraídos da CVM."""
    alerts: list[str] = []

    cap = dossier.capital_social
    if cap is None or cap.acoes_ex_tesouraria_mi <= 0:
        alerts.append("Capital Social ausente ou total de ações ex-tesouraria <= 0 (`num_acoes` indisponível).")

    bp_active = dossier.balanco_itr_recente or dossier.balanco_dfp_anual
    bp_itr = dossier.balanco_itr_recente
    bp_dfp = dossier.balanco_dfp_anual

    if bp_active is None:
        alerts.append("Balanço Patrimonial (ITR e DFP) ausente no dossiê CVM.")
    else:
        if bp_active.patrimonio_liquido_controlador_mi <= 0 or bp_active.vpa_controlador_rs <= 0:
            alerts.append(
                f"Patrimônio Líquido Controlador (`R$ {bp_active.patrimonio_liquido_controlador_mi:,.2f} Mi`) "
                f"ou VPA (`R$ {bp_active.vpa_controlador_rs:.4f}`) não positivo em `{bp_active.dt_refer}`."
            )
        if (
            bp_itr is not None
            and bp_dfp is not None
            and bp_dfp.dt_refer != bp_itr.dt_refer
            and abs(bp_dfp.patrimonio_liquido_controlador_mi) > 0
        ):
            pl_jump_pct = (
                (bp_itr.patrimonio_liquido_controlador_mi - bp_dfp.patrimonio_liquido_controlador_mi)
                / abs(bp_dfp.patrimonio_liquido_controlador_mi)
                * 100.0
            )
            if abs(pl_jump_pct) > 100.0:
                alerts.append(
                    f"Variação estrutural relevante de PL Controlador ({pl_jump_pct:+.1f}% entre DFP "
                    f"`{bp_dfp.dt_refer}` e ITR `{bp_itr.dt_refer}`) — verificar possível M&A ou reorganização."
                )

    hist = dossier.historico_anual
    sorted_keys = sorted(hist.keys())

    # Detecta saltos >100% YoY de PL implícito quando o ROE contábil está disponível em anos consecutivos
    implied_pls: list[tuple[str, float]] = []
    for k in sorted_keys:
        pf = hist[k]
        if pf.roe_contabil_pct is not None and pf.roe_contabil_pct != 0 and pf.lucro_liquido_controlador_mi != 0:
            implied_pls.append((pf.periodo, pf.lucro_liquido_controlador_mi / (pf.roe_contabil_pct / 100.0)))
    for idx in range(1, len(implied_pls)):
        prev_per, prev_pl = implied_pls[idx - 1]
        curr_per, curr_pl = implied_pls[idx]
        if abs(prev_pl) > 0:
            yoy_pl_pct = (curr_pl - prev_pl) / abs(prev_pl) * 100.0
            if abs(yoy_pl_pct) > 100.0:
                alerts.append(
                    f"Salto estrutural YoY de PL implícito ({yoy_pl_pct:+.1f}% entre `{prev_per}` e `{curr_per}`) "
                    "— verificar possível M&A ou reorganização societária."
                )

    all_periods: list[PeriodFinancials] = [hist[k] for k in sorted_keys]
    if dossier.itr_acumulado_ytd is not None:
        all_periods.append(dossier.itr_acumulado_ytd)

    neg_da = [f"{p.periodo} (R$ {p.depreciacao_amortizacao_mi:,.2f} Mi)" for p in all_periods if p.depreciacao_amortizacao_mi < 0]
    if neg_da:
        alerts.append(f"Depreciação & Amortização negativa em {', '.join(neg_da)} — verificar sinal/estorno na DFC CVM.")

    if not hist:
        alerts.append("Série histórica anual (DRE/DFC) ausente no dossiê CVM.")
        return alerts

    latest = hist[sorted_keys[-1]]
    if latest.roe_contabil_pct is None:
        alerts.append(f"ROE Contábil indisponível (`None`) no exercício `{latest.periodo}`.")

    if model_type == "dcf_fcff":
        if latest.receita_liquida_mi == 0.0:
            alerts.append(f"Receita Líquida zerada (`0.00`) em `{latest.periodo}` (campo crítico para DCF).")
        if latest.depreciacao_amortizacao_mi == 0.0:
            alerts.append(f"Depreciação & Amortização zerada (`0.00`) em `{latest.periodo}` (verificar DFC CVM).")
        if latest.capex_imobilizado_intangivel_mi == 0.0:
            alerts.append(f"CapEx Caixa zerado (`0.00`) em `{latest.periodo}` (verificar investimentos no release).")
        if not dossier.resumo_series_dcf.anos:
            alerts.append("Vetores históricos de FCFF (`resumo_series_dcf`) vazios.")
    elif model_type == "gordon_ddm":
        if latest.lucro_liquido_controlador_mi == 0.0:
            alerts.append(f"Lucro Líquido Controlador zerado (`0.00`) em `{latest.periodo}` (crítico para Gordon/DDM).")
        if latest.receita_liquida_mi == 0.0 and latest.equivalencia_patrimonial_mi == 0.0:
            alerts.append(
                f"Receita Líquida e Equivalência Patrimonial zeradas (`0.00`) em `{latest.periodo}` — "
                "verificar DRE/MEP no release."
            )
        if latest.dividendos_jcp_pagos_mi == 0.0:
            alerts.append(
                f"Dividendos e JCP Pagos zerados (`0.00`) em `{latest.periodo}` — verificar payout no release."
            )
    elif model_type == "sotp_holding":
        ctrl_ind = dossier.controladora_individual
        if ctrl_ind is None:
            alerts.append("Visão Controladora Individual ausente (dívida e G&A da holding indisponíveis via CVM).")
        else:
            if ctrl_ind.despesas_gerais_adm_anual_dfp_mi == 0.0:
                alerts.append(
                    "Despesas Gerais & Adm. da Controladora Individual zeradas (`0.00`) — verificar G&A no release."
                )
            if ctrl_ind.dividendos_jcp_recebidos_anual_dfp_mi == 0.0:
                alerts.append("Dividendos/JCP recebidos pela Controladora Individual zerados (`0.00`).")
        if latest.equivalencia_patrimonial_mi == 0.0:
            alerts.append(f"Equivalência Patrimonial zerada (`0.00`) em `{latest.periodo}` para holding SOTP.")
    elif model_type == "saude_ans":
        if latest.receita_liquida_mi == 0.0:
            alerts.append(f"Receita Líquida (contraprestações) zerada (`0.00`) em `{latest.periodo}`.")
        if latest.lucro_liquido_controlador_mi == 0.0:
            alerts.append(f"Lucro Líquido Controlador zerado (`0.00`) em `{latest.periodo}`.")

    return alerts


def format_cvm_markdown(dossier: CvmAccountingDossier) -> str:
    """Formata CvmAccountingDossier em Markdown adaptado ao modelo para a Fase 1."""
    model_type = route_company(dossier.ticker).modelo_recomendado
    lines: list[str] = [
        "=" * 80,
        f" DOSSIÊ CONTÁBIL CVM (DADOS ABERTOS OFICIAIS) — {dossier.ticker} ({dossier.denom_cia or ''})",
        f" Código CVM: {dossier.cd_cvm} | CNPJ: {dossier.cnpj_cia or 'N/D'} | Escala Normalizada: R$ Milhões",
        "=" * 80,
    ]

    cap = dossier.capital_social
    lines.append("\n### 1. COMPOSIÇÃO DO CAPITAL SOCIAL (EX-TESOURARIA)")
    if cap is not None:
        lines.append(f"- **Data de Referência**: `{cap.dt_refer}` (Versão {cap.versao})")
        lines.append(
            f"- **Ações ON Ex-Tesouraria**: `{cap.acoes_on_ex_tesouraria_mi:.4f} Mi` "
            f"(Emitidas: `{cap.acoes_on_total_mi:.4f} Mi`)"
        )
        lines.append(
            f"- **Ações PN Ex-Tesouraria**: `{cap.acoes_pn_ex_tesouraria_mi:.4f} Mi` "
            f"(Emitidas: `{cap.acoes_pn_total_mi:.4f} Mi`)"
        )
        lines.append(
            f"- **TOTAL DE AÇÕES EX-TESOURARIA (`num_acoes` / `num_acoes_holding`)**: "
            f"**`{cap.acoes_ex_tesouraria_mi:.4f}`** milhões (Tesouraria: `{cap.acoes_tesouraria_mi:.4f} Mi`)"
        )
    else:
        lines.append("- *Composição do capital não localizada no arquivo CVM.*")

    lines.extend(_format_balance_sheet_section(dossier, model_type))

    hist = dossier.historico_anual
    itr_ytd = dossier.itr_acumulado_ytd
    cols = list(hist.keys())
    if itr_ytd is not None:
        cols.append(itr_ytd.periodo)

    if cols:
        lines.append("\n### 3. SÉRIE HISTÓRICA DRE & DFC (R$ Milhões)")
        lines.append("| Indicador Contábil | " + " | ".join(cols) + " |")
        lines.append("|---|" + "|".join(["---:" for _ in cols]) + "|")

        def _row_vals(attr: str) -> str:
            vals: list[str] = []
            for c in hist.keys():
                v = getattr(hist[c], attr)
                vals.append(f"{v:,.2f}" if isinstance(v, (int, float)) else "N/D")
            if itr_ytd is not None:
                v = getattr(itr_ytd, attr)
                vals.append(f"{v:,.2f}" if isinstance(v, (int, float)) else "N/D")
            return "| " + " | ".join(vals) + " |"

        for label, attr in _METRICS_BY_MODEL[model_type]:
            lines.append(f"| {label} {_row_vals(attr)}")

    res_dcf = dossier.resumo_series_dcf
    if model_type == "dcf_fcff" and res_dcf.anos:
        lines.append(
            "\n### 4. VETORES HISTÓRICOS PRONTOS PARA O JSON SPEC "
            "(`growth_context.historico_fcf` e `growth_context.cagr_historico`)"
        )
        f_com = json.dumps([round(v, 2) for v in res_dcf.historico_fcff_com_ifrs16_mi])
        f_ex = json.dumps([round(v, 2) for v in res_dcf.historico_fcff_ex_ifrs16_mi])
        lines.append(
            f"- **Padrão (Com IFRS 16 na Dívida)**: `\"historico_fcf\": {f_com}`, "
            f"`\"cagr_historico\": {json.dumps(res_dcf.cagr_fcff_com_ifrs16_pct)}`"
        )
        lines.append(
            f"- **Telecom/Varejo (`telecom.ifrs16_expurgado: true`)**: `\"historico_fcf\": {f_ex}`, "
            f"`\"cagr_historico\": {json.dumps(res_dcf.cagr_fcff_ex_ifrs16_pct)}`"
        )

    alerts = _detect_data_quality_alerts(dossier, model_type)
    if alerts:
        lines.append("\n### Alertas de Qualidade de Dados")
        for alert in alerts:
            lines.append(f"- ⚠ {alert}")

    return "\n".join(lines)


def format_pdf_slices_markdown(dossier: PdfDossier) -> str:
    """Formata os recortes cirúrgicos de PdfDossier em Markdown conciso para o agente."""
    lines: list[str] = [
        "=" * 80,
        f" EXTRAÇÃO CIRÚRGICA DE PDFs LOCAIS (`reports/`) — {dossier.ticker}",
        "=" * 80,
    ]

    docs = dossier.documents
    if not docs:
        lines.append(
            "\n- *Nenhum PDF correspondente ao ticker foi encontrado em `reports/`.*\n"
            "  *(Dica: Os dados contábeis societários já foram integralmente extraídos via CVM acima. "
            "Caso deseje indicadores gerenciais não-contábeis como EBITDA-AL ou Guidance, adicione o Release de Resultados em `reports/`)*."
        )
        return "\n".join(lines)

    lines.append(f"\nForam localizados **{len(docs)} arquivo(s) PDF** para `{dossier.ticker}`:")
    for d in docs:
        lines.append(
            f"- `{d.filename}` (Tipo: **{d.doc_kind}** | Total: {d.total_pages} págs. | "
            f"Recortadas cirurgicamente: **{d.sliced_pages_count} págs.**)"
        )

    for d in docs:
        lines.append("\n" + "-" * 80)
        lines.append(
            f"### 📄 {d.filename} ({d.doc_kind} — {d.sliced_pages_count}/{d.total_pages} páginas extraídas)"
        )
        lines.append("-" * 80)
        if not d.slices:
            lines.append("- *Nenhuma seção gerencial/nota crítica adicional destacada neste documento.*")
            continue
        for sl in d.slices:
            topics_str = " | ".join(sl.topicos)
            lines.append(f"\n#### [Página {sl.pagina}] {topics_str}")
            lines.append("```text")
            lines.append(sl.trecho)
            lines.append("```")

    return "\n".join(lines)
