"""Passos puros de ponte EV -> Equity (quase-dívidas e escudo fiscal), margem de segurança e SOTP NAV."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from valuation_engine.schemas.common import ScenarioResult
from valuation_engine.schemas.inputs import HoldingInput, HoldingStakeInput, QuasiDebtInput
from valuation_engine.schemas.outputs import QuasiDebtResult, ResolvedStakeResult, ValuationResult


class EquityBridgeResult(BaseModel):
    model_config = ConfigDict()

    enterprise_value_bruto: float
    enterprise_value: float
    equity_value_oficial: float
    preco_justo_oficial: float
    preco_teto_oficial: float
    divida_oficial: float
    cenarios: list[ScenarioResult]


class SOTPNavResult(BaseModel):
    model_config = ConfigDict()

    total_mercado_bruto_mi: float
    total_intrinseco_bruto_mi: float
    total_proventos_recebidos_mi: float
    vp_despesas_adm_holding_mi: float
    vazamento_pis_cofins_jcp_mi: float
    nav_mercado_liquido_mi: float
    nav_intrinseco_liquido_mi: float
    desconto_holding_residual_intrinseco_pct: float
    desconto_holding_residual_mercado_pct: float
    dpa_holding_projetado: float
    preco_justo: float
    preco_teto: float
    cenarios: list[ScenarioResult]


def apply_margin_of_safety(preco_justo: float, margem_seguranca_pct: float) -> float:
    """Aplica margem de segurança percentual sobre o preço justo."""
    return max(0.0, float(preco_justo)) * (1.0 - (float(margem_seguranca_pct) / 100.0))


def calculate_quasi_debt(divida: QuasiDebtInput) -> QuasiDebtResult:
    """Calcula segregação ortogonal de quase-dívidas e benefícios fiscais (IRPJ/CSLL)."""
    divida_fin_liq = float(divida.divida_financeira_liquida)
    tax_rate = float(divida.aliquota_ir_csll) / 100.0

    if divida.pct_contingencia_dedutivel is None:
        pct_ded_val = 100.0 if float(divida.passivos_contingentes) > 0 else 0.0
    else:
        pct_ded_val = float(divida.pct_contingencia_dedutivel)

    regulatorio_bruto = float(divida.passivos_regulatorios)
    if regulatorio_bruto > 0:
        regulatorio = regulatorio_bruto * (1.0 - tax_rate)
        beneficio_fiscal_regulatorio = regulatorio_bruto - regulatorio
    else:
        regulatorio = regulatorio_bruto
        beneficio_fiscal_regulatorio = 0.0

    if float(divida.passivos_contingentes) > 0:
        contingentes_bruto = float(divida.passivos_contingentes)
        outros_nao_dedutiveis = float(divida.outros_passivos)
    elif pct_ded_val > 0.0 and float(divida.outros_passivos) != 0.0:
        contingentes_bruto = float(divida.outros_passivos)
        outros_nao_dedutiveis = 0.0
    else:
        contingentes_bruto = 0.0
        outros_nao_dedutiveis = float(divida.outros_passivos)

    pct_dedutivel = pct_ded_val / 100.0
    contingentes_dedutiveis = contingentes_bruto * pct_dedutivel
    contingentes_nao_dedutiveis = contingentes_bruto - contingentes_dedutiveis

    contingentes_liquidos_dedutiveis = contingentes_dedutiveis * (1.0 - tax_rate)
    contingentes_liquidos = contingentes_liquidos_dedutiveis + contingentes_nao_dedutiveis
    beneficio_fiscal_quase_divida = (
        contingentes_dedutiveis - contingentes_liquidos_dedutiveis
    ) + beneficio_fiscal_regulatorio

    quase_dividas_total_liquidas = contingentes_liquidos + regulatorio + outros_nao_dedutiveis
    divida_total_ajustada = divida_fin_liq + quase_dividas_total_liquidas
    usa_cenario_ajustado = contingentes_bruto > 0 or regulatorio != 0.0 or outros_nao_dedutiveis != 0.0

    return QuasiDebtResult(
        divida_financeira_liquida=round(divida_fin_liq, 2),
        passivos_contingentes_bruto=round(contingentes_bruto, 2),
        passivos_contingentes_liquidos=round(contingentes_liquidos, 2),
        beneficio_fiscal_quase_divida_mi=round(beneficio_fiscal_quase_divida, 2),
        passivos_regulatorios=round(regulatorio, 2),
        ativo_regulatorio_mi=round(abs(regulatorio), 2) if regulatorio < 0 else 0.0,
        outros_passivos_nao_dedutiveis=round(outros_nao_dedutiveis, 2),
        outros_passivos_deduzidos=round(quase_dividas_total_liquidas, 2),
        divida_total_ajustada=round(divida_total_ajustada, 2),
        usa_cenario_ajustado=usa_cenario_ajustado,
    )


def bridge_ev_to_equity(
    soma_pv_fluxos: float,
    vp_terminal: float,
    provisao_queima_caixa: float,
    quasi_debt: QuasiDebtResult,
    num_acoes: float,
    margem_seguranca_pct: float,
) -> EquityBridgeResult:
    """Executa ponte Enterprise Value -> Equity Value nos cenários Base e Ajustado por quase-dívidas."""
    if num_acoes <= 0:
        raise ValueError("O número de ações deve ser maior que zero.")

    enterprise_value_bruto = float(soma_pv_fluxos) + float(vp_terminal)
    enterprise_value = enterprise_value_bruto - float(provisao_queima_caixa)

    equity_value_base = enterprise_value - quasi_debt.divida_financeira_liquida
    preco_justo_base = max(0.0, equity_value_base / float(num_acoes))
    preco_teto_base = apply_margin_of_safety(preco_justo_base, margem_seguranca_pct)

    equity_value_ajustado = enterprise_value - quasi_debt.divida_total_ajustada
    preco_justo_ajustado = max(0.0, equity_value_ajustado / float(num_acoes))
    preco_teto_ajustado = apply_margin_of_safety(preco_justo_ajustado, margem_seguranca_pct)

    cenario_base = ScenarioResult(
        nome="cenario_base",
        descricao="DCF Econômico sem dedução de passivos contingentes/regulatórios",
        equity_value=round(equity_value_base, 2),
        preco_justo=round(preco_justo_base, 2),
        preco_teto=round(preco_teto_base, 2),
    )
    cenario_ajustado = ScenarioResult(
        nome="cenario_ajustado",
        descricao="DCF Ajustado deduzindo passivos regulatórios e quase-dívidas líquidas de impostos",
        equity_value=round(equity_value_ajustado, 2),
        preco_justo=round(preco_justo_ajustado, 2),
        preco_teto=round(preco_teto_ajustado, 2),
    )

    if quasi_debt.usa_cenario_ajustado:
        preco_justo_final = preco_justo_ajustado
        preco_teto_final = preco_teto_ajustado
        equity_value_final = equity_value_ajustado
        divida_final = quasi_debt.divida_total_ajustada
    else:
        preco_justo_final = preco_justo_base
        preco_teto_final = preco_teto_base
        equity_value_final = equity_value_base
        divida_final = quasi_debt.divida_financeira_liquida

    return EquityBridgeResult(
        enterprise_value_bruto=round(enterprise_value_bruto, 2),
        enterprise_value=round(enterprise_value, 2),
        equity_value_oficial=round(equity_value_final, 2),
        preco_justo_oficial=round(preco_justo_final, 2),
        preco_teto_oficial=round(preco_teto_final, 2),
        divida_oficial=round(divida_final, 2),
        cenarios=[cenario_base, cenario_ajustado],
    )


def resolve_holding_stakes(participacoes: list[HoldingStakeInput]) -> list[ResolvedStakeResult]:
    """Resolve participações de holding impondo regra anti-bolha e leitura cega via BlindValuationRef."""
    if not participacoes:
        raise ValueError("A holding deve possuir ao menos uma participação societária/investida no SOTP.")

    resolved: list[ResolvedStakeResult] = []
    for part in participacoes:
        qtd = float(part.quantidade_acoes)
        p_mercado = float(part.preco_mercado)
        dpa_investida = float(part.dpa_esperado)

        if part.preco_justo_intrinseco is not None and float(part.preco_justo_intrinseco) > 0:
            p_intrinseco = float(part.preco_justo_intrinseco)
            fonte: Literal["intrinseco_calculado", "valuation_ref"] = "intrinseco_calculado"
        elif part.valuation_ref is not None:
            ref_path = Path(part.valuation_ref.valuation_json_path)
            try:
                raw_json = ref_path.read_text(encoding="utf-8")
                ref_result = ValuationResult.model_validate_json(raw_json)
            except (FileNotFoundError, OSError, ValueError) as exc:
                raise ValueError(
                    f"Falha ao carregar valuation_ref '{part.valuation_ref.valuation_json_path}' "
                    f"para a investida '{part.nome}': {exc}"
                ) from exc

            if ref_result.preco_justo <= 0:
                raise ValueError(
                    f"SOTP Violado: O arquivo '{part.valuation_ref.valuation_json_path}' da investida '{part.nome}' "
                    f"possui preço justo intrínseco inválido ({ref_result.preco_justo})."
                )
            p_intrinseco = float(ref_result.preco_justo)
            fonte = "valuation_ref"
        else:
            raise ValueError(
                f"SOTP Violado: A investida '{part.nome}' não possui preço justo intrínseco informado. "
                "O uso de cotação de mercado como fallback para investidas principais é proibido."
            )

        val_mercado = qtd * p_mercado
        val_intrinseco = qtd * p_intrinseco
        proventos = qtd * dpa_investida

        resolved.append(
            ResolvedStakeResult(
                nome=part.nome,
                ticker=part.ticker.upper(),
                quantidade_acoes_mi=round(qtd, 2),
                preco_mercado=round(p_mercado, 2),
                preco_justo_intrinseco=round(p_intrinseco, 2),
                fonte_preco_intrinseco=fonte,
                valor_mercado_bruto_mi=round(val_mercado, 2),
                valor_intrinseco_bruto_mi=round(val_intrinseco, 2),
                dpa_recebido_pela_holding=round(dpa_investida, 4),
                proventos_totais_mi=round(proventos, 2),
            )
        )

    return resolved


def calculate_sotp_nav(
    req: HoldingInput,
    stakes: list[ResolvedStakeResult],
    ke_holding_efetivo: float,
) -> SOTPNavResult:
    """Calcula NAV Intrínseco e de Mercado, harmonizando VP das despesas adm e vazamento PIS/COFINS sobre JCP."""
    if req.num_acoes_holding <= 0:
        raise ValueError("O número de ações da holding deve ser maior que zero.")
    if not stakes:
        raise ValueError("A holding deve possuir ao menos uma participação societária/investida no SOTP.")

    total_mercado_bruto = sum(s.valor_mercado_bruto_mi for s in stakes)
    total_intrinseco_bruto = sum(s.valor_intrinseco_bruto_mi for s in stakes)
    total_proventos_recebidos = sum(s.proventos_totais_mi for s in stakes)

    div_holding = float(req.divida_liquida_holding)
    desp_adm = float(req.despesas_adm_holding)
    ke_h_dec = float(ke_holding_efetivo) / 100.0
    t_holding = float(req.aliquota_ir_holding_pct) / 100.0

    g_inflacao = 0.035
    if desp_adm > 0 and ke_h_dec > g_inflacao:
        vp_despesas_adm = (desp_adm * (1.0 - t_holding)) / (ke_h_dec - g_inflacao)
    else:
        vp_despesas_adm = 0.0

    desconto_dec = float(req.desconto_holding_pct) / 100.0
    nav_pre_desp_mercado = total_mercado_bruto - div_holding
    nav_pre_desp_intrinseco = total_intrinseco_bruto - div_holding

    if req.deduzir_despesas_do_desconto and vp_despesas_adm > 0:
        peso_adm_mercado = (vp_despesas_adm / nav_pre_desp_mercado) if nav_pre_desp_mercado > 0 else 0.0
        peso_adm_intrinseco = (vp_despesas_adm / nav_pre_desp_intrinseco) if nav_pre_desp_intrinseco > 0 else 0.0
        desconto_res_mercado = max(0.0, desconto_dec - peso_adm_mercado)
        desconto_res_intrinseco = max(0.0, desconto_dec - peso_adm_intrinseco)
    else:
        desconto_res_mercado = desconto_dec
        desconto_res_intrinseco = desconto_dec

    nav_mercado_liquido = nav_pre_desp_mercado - vp_despesas_adm
    preco_mercado_sem_desconto = max(0.0, nav_mercado_liquido / float(req.num_acoes_holding))
    preco_mercado_com_desconto = preco_mercado_sem_desconto * (1.0 - desconto_res_mercado)
    preco_mercado_teto = apply_margin_of_safety(preco_mercado_com_desconto, req.margem_seguranca)

    nav_intrinseco_liquido = nav_pre_desp_intrinseco - vp_despesas_adm
    preco_intrinseco_sem_desconto = max(0.0, nav_intrinseco_liquido / float(req.num_acoes_holding))
    preco_justo_intrinseco_com_desconto = preco_intrinseco_sem_desconto * (1.0 - desconto_res_intrinseco)

    preco_justo_final = preco_justo_intrinseco_com_desconto
    preco_teto_final = apply_margin_of_safety(preco_justo_final, req.margem_seguranca)

    vazamento_pis_cofins = total_proventos_recebidos * (float(req.pct_jcp) / 100.0) * 0.0925
    if req.dpa_projetado_holding is not None and req.dpa_projetado_holding > 0:
        dpa_holding = float(req.dpa_projetado_holding)
    else:
        fluxo_liquido_holding = max(0.0, total_proventos_recebidos - desp_adm - vazamento_pis_cofins)
        dpa_holding = fluxo_liquido_holding / float(req.num_acoes_holding)

    cenarios = [
        ScenarioResult(
            nome="sotp_mercado",
            descricao="SOTP baseado na cotação de mercado atual das investidas na B3",
            nav_liquido_mi=round(nav_mercado_liquido, 2),
            preco_sem_desconto=round(preco_mercado_sem_desconto, 2),
            preco_justo=round(preco_mercado_com_desconto, 2),
            preco_teto=round(preco_mercado_teto, 2),
        ),
        ScenarioResult(
            nome="sotp_intrinseco",
            descricao="SOTP fundamentalista usando o Valor Justo intrínseco das investidas",
            nav_liquido_mi=round(nav_intrinseco_liquido, 2),
            preco_sem_desconto=round(preco_intrinseco_sem_desconto, 2),
            preco_justo=round(preco_justo_intrinseco_com_desconto, 2),
            preco_teto=round(preco_teto_final, 2),
        ),
    ]

    return SOTPNavResult(
        total_mercado_bruto_mi=round(total_mercado_bruto, 2),
        total_intrinseco_bruto_mi=round(total_intrinseco_bruto, 2),
        total_proventos_recebidos_mi=round(total_proventos_recebidos, 2),
        vp_despesas_adm_holding_mi=round(vp_despesas_adm, 2),
        vazamento_pis_cofins_jcp_mi=round(vazamento_pis_cofins, 2),
        nav_mercado_liquido_mi=round(nav_mercado_liquido, 2),
        nav_intrinseco_liquido_mi=round(nav_intrinseco_liquido, 2),
        desconto_holding_residual_intrinseco_pct=round(desconto_res_intrinseco * 100.0, 2),
        desconto_holding_residual_mercado_pct=round(desconto_res_mercado * 100.0, 2),
        dpa_holding_projetado=round(dpa_holding, 4),
        preco_justo=round(preco_justo_final, 2),
        preco_teto=round(preco_teto_final, 2),
        cenarios=cenarios,
    )
