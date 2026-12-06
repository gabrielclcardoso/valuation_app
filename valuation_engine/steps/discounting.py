"""Passos puros de projeção temporal, valor terminal e desconto (DCF, Gordon, Clean Surplus DDM, Saúde ANS)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from valuation_engine.schemas.common import ProjectionYear, TerminalValueResult
from valuation_engine.schemas.inputs import SaudeInput
from valuation_engine.steps.guardrails import SaudeEffectiveParams


class GordonResult(BaseModel):
    model_config = ConfigDict()

    p_vp_justo: float
    preco_justo_gordon: float
    lpa_teorico: float
    dpa_base: float
    payout_efetivo_pct: float
    payout_sustentavel_perp_dec: float
    payout_sustentavel_teorico_pct: float
    g_sustentavel_payout_adotado_pct: float


class CleanSurplusDDMResult(BaseModel):
    model_config = ConfigDict()

    projecoes: list[ProjectionYear]
    soma_pv_dpa: float
    vp_terminal_dpa: float
    preco_justo_ddm: float


class SaudeDDMResult(BaseModel):
    model_config = ConfigDict()

    projecoes: list[ProjectionYear]
    soma_pv: float
    vp_terminal: float
    preco_justo: float
    lucro_liquido_base_mi: float
    retencao_ans_base_mi: float
    lucro_distribuivel_base_mi: float
    proventos_base_mi: float
    dpa_base: float
    reserva_livre_acumulada_mi: float
    fcfe_regulatorio_terminal_mi: float
    dpa_terminal: float
    taxas_efetivas: list[float]


def project_by_growth_rates(
    fclf_inicial: float,
    taxas_crescimento: list[float],
    wacc_dec: float,
) -> tuple[list[ProjectionYear], float, float]:
    """Projeta fluxos explícitos por taxas anuais de crescimento e calcula soma dos VPs."""
    if not taxas_crescimento:
        raise ValueError("É necessário informar taxas_crescimento não vazio.")

    soma_pv = 0.0
    projecoes: list[ProjectionYear] = []
    fcf_atual = float(fclf_inicial)

    for t, taxa in enumerate(taxas_crescimento, start=1):
        g_dec = float(taxa) / 100.0
        fcf_atual = fcf_atual * (1.0 + g_dec)
        pv = fcf_atual / ((1.0 + wacc_dec) ** t)
        soma_pv += pv
        projecoes.append(
            ProjectionYear(
                ano=t,
                crescimento_pct=round(float(taxa), 2),
                fluxo_projetado=round(fcf_atual, 2),
                valor_presente=round(pv, 2),
                extras={},
            )
        )

    return projecoes, soma_pv, fcf_atual


def project_explicit_flows(
    fluxos_efetivos: list[float],
    wacc_dec: float,
) -> tuple[list[ProjectionYear], float, float]:
    """Projeta e desconta vetor explícito de FCFF (Curva J) retornando projeções, soma dos VPs e FCFF final."""
    if not fluxos_efetivos:
        raise ValueError("É necessário informar fluxos_efetivos não vazio.")

    soma_pv = 0.0
    projecoes: list[ProjectionYear] = []
    fcf_atual = float(fluxos_efetivos[-1])

    for t, fcf_val in enumerate(fluxos_efetivos, start=1):
        fcf_t = float(fcf_val)
        if t == 1:
            g_pct = 0.0
        else:
            prev_fcf = float(fluxos_efetivos[t - 2])
            g_pct = round(((fcf_t / prev_fcf) - 1.0) * 100.0, 2) if prev_fcf > 0 else 0.0
        pv = fcf_t / ((1.0 + wacc_dec) ** t)
        soma_pv += pv
        projecoes.append(
            ProjectionYear(
                ano=t,
                crescimento_pct=g_pct,
                fluxo_projetado=round(fcf_t, 2),
                valor_presente=round(pv, 2),
                extras={},
            )
        )

    return projecoes, soma_pv, fcf_atual


def calculate_terminal_perpetuity(
    fcf_ultimo_ano: float,
    wacc_dec: float,
    g_perp_dec: float,
    periodo_explicito: int,
) -> TerminalValueResult:
    """Calcula Valor Terminal por perpetuidade de Gordon e traz a Valor Presente em t=0."""
    if wacc_dec <= g_perp_dec:
        raise ValueError("WACC deve ser estritamente maior que g_perp para perpetuidade.")

    fcf_terminal = float(fcf_ultimo_ano) * (1.0 + g_perp_dec)
    valor_terminal = fcf_terminal / (wacc_dec - g_perp_dec)
    vp_terminal = valor_terminal / ((1.0 + wacc_dec) ** periodo_explicito)

    return TerminalValueResult(
        fluxo_terminal=round(fcf_terminal, 2),
        valor_terminal_bruto=round(valor_terminal, 2),
        vp_terminal=round(vp_terminal, 2),
        fator_anuidade_finita=None,
        vp_rab_indenizavel_em_t_mi=0.0,
    )


def calculate_finite_concession_terminal(
    fcf_ultimo_ano: float,
    wacc_dec: float,
    g_perp_dec: float,
    periodo_explicito: int,
    prazo_concessao_anos: int,
    rab_indenizavel_mi: float = 0.0,
    ipca_ref_dec: float = 0.035,
) -> TerminalValueResult:
    """Calcula Valor Terminal para concessão finita: anuidade crescente + RAB indenizável corrigida por IPCA."""
    if wacc_dec <= g_perp_dec:
        raise ValueError("WACC deve ser estritamente maior que g_perp para anuidade finita.")
    if prazo_concessao_anos <= 0:
        raise ValueError("prazo_concessao_anos deve ser maior que zero.")

    fcf_terminal = float(fcf_ultimo_ano) * (1.0 + g_perp_dec)
    anos_remanescentes = max(0, int(prazo_concessao_anos) - int(periodo_explicito))
    if anos_remanescentes > 0:
        fator_anuidade = 1.0 - (((1.0 + g_perp_dec) / (1.0 + wacc_dec)) ** anos_remanescentes)
        vt_anuidade = (fcf_terminal / (wacc_dec - g_perp_dec)) * fator_anuidade
    else:
        fator_anuidade = 0.0
        vt_anuidade = 0.0

    rab_nominal_final = float(rab_indenizavel_mi) * ((1.0 + ipca_ref_dec) ** int(prazo_concessao_anos))
    vp_rab_em_t = rab_nominal_final / ((1.0 + wacc_dec) ** anos_remanescentes) if rab_indenizavel_mi > 0 else 0.0
    valor_terminal = vt_anuidade + vp_rab_em_t
    vp_terminal = valor_terminal / ((1.0 + wacc_dec) ** periodo_explicito)

    return TerminalValueResult(
        fluxo_terminal=round(fcf_terminal, 2),
        valor_terminal_bruto=round(valor_terminal, 2),
        vp_terminal=round(vp_terminal, 2),
        fator_anuidade_finita=round(fator_anuidade, 6),
        vp_rab_indenizavel_em_t_mi=round(vp_rab_em_t, 2),
    )


def calculate_gordon_pvp(
    vpa: float,
    roe_pct: float,
    ke_pct: float,
    cresc_perp_pct: float,
    payout_pct: float | None = 50.0,
    dpa_projetado: float | None = None,
) -> GordonResult:
    """Calcula P/VP Justo pelo Modelo de Gordon (ROE vs Ke), payout sustentável e DPA base de Ano 1."""
    ke_dec = float(ke_pct) / 100.0
    g_perp_dec = float(cresc_perp_pct) / 100.0
    roe_dec = float(roe_pct) / 100.0
    vpa_val = float(vpa)

    if ke_dec <= g_perp_dec:
        raise ValueError(
            f"O Custo de Capital Próprio Ke ({ke_pct}%) deve ser estritamente maior que o Crescimento Perpétuo ({cresc_perp_pct}%)."
        )
    if vpa_val <= 0:
        raise ValueError("O VPA (Valor Patrimonial por Ação) deve ser maior que zero.")

    payout_dec = (float(payout_pct) / 100.0) if payout_pct is not None else None
    payout_sustentavel_perp = max(0.0, min(1.0, 1.0 - (g_perp_dec / roe_dec))) if roe_dec > 0 else 0.0
    payout_ref_dec = payout_dec if payout_dec is not None else payout_sustentavel_perp
    g_sustentavel_do_payout = (roe_dec * (1.0 - payout_ref_dec)) * 100.0

    p_vp_justo = max(0.0, (roe_dec - g_perp_dec) / (ke_dec - g_perp_dec))
    preco_justo_gordon = p_vp_justo * vpa_val

    lpa_teorico = vpa_val * roe_dec
    if dpa_projetado is not None and dpa_projetado > 0:
        dpa_base = float(dpa_projetado)
        payout_efetivo = (dpa_base / lpa_teorico * 100.0) if lpa_teorico > 0 else (payout_sustentavel_perp * 100.0)
    elif payout_pct is not None and payout_dec is not None:
        dpa_base = lpa_teorico * payout_dec
        payout_efetivo = float(payout_pct)
    else:
        dpa_base = lpa_teorico * payout_sustentavel_perp
        payout_efetivo = payout_sustentavel_perp * 100.0

    return GordonResult(
        p_vp_justo=p_vp_justo,
        preco_justo_gordon=preco_justo_gordon,
        lpa_teorico=lpa_teorico,
        dpa_base=dpa_base,
        payout_efetivo_pct=payout_efetivo,
        payout_sustentavel_perp_dec=payout_sustentavel_perp,
        payout_sustentavel_teorico_pct=payout_sustentavel_perp * 100.0,
        g_sustentavel_payout_adotado_pct=g_sustentavel_do_payout,
    )


def project_clean_surplus_ddm(
    vpa: float,
    roe_pct: float,
    ke_pct: float,
    cresc_perp_pct: float,
    dpa_base: float,
    lpa_teorico: float,
    payout_sustentavel_perp_dec: float,
    taxas_crescimento_dpa: list[float],
    alinhar_dpa_base_ano1: bool = True,
) -> CleanSurplusDDMResult:
    """Projeta DDM Multiestágio com contabilidade Clean Surplus (VPA_t = VPA_{t-1} + LPA_t - DPA_t)."""
    if not taxas_crescimento_dpa:
        raise ValueError("taxas_crescimento_dpa deve ser não vazia no DDM multiestágio.")

    ke_dec = float(ke_pct) / 100.0
    g_perp_dec = float(cresc_perp_pct) / 100.0
    roe_dec = float(roe_pct) / 100.0
    if ke_dec <= g_perp_dec:
        raise ValueError("Ke deve ser estritamente maior que g_perp.")

    taxas = [float(t) for t in taxas_crescimento_dpa]
    g1_dec = taxas[0] / 100.0
    if alinhar_dpa_base_ano1 and (1.0 + g1_dec) > 0.0:
        dpa_atual = float(dpa_base) / (1.0 + g1_dec)
        lpa_atual = float(lpa_teorico) / (1.0 + g1_dec)
    else:
        dpa_atual = float(dpa_base)
        lpa_atual = float(lpa_teorico)

    vpa_atual = float(vpa)
    soma_pv_dpa = 0.0
    projecoes: list[ProjectionYear] = []

    for t, taxa in enumerate(taxas, start=1):
        g_dec = float(taxa) / 100.0
        vpa_inicio_ano = vpa_atual
        dpa_atual = dpa_atual * (1.0 + g_dec)
        lpa_atual = lpa_atual * (1.0 + g_dec)
        vpa_atual = vpa_atual + lpa_atual - dpa_atual
        roe_implicito_t = (lpa_atual / vpa_inicio_ano * 100.0) if vpa_inicio_ano > 0 else 0.0
        pv = dpa_atual / ((1.0 + ke_dec) ** t)
        soma_pv_dpa += pv
        projecoes.append(
            ProjectionYear(
                ano=t,
                crescimento_pct=round(float(taxa), 2),
                fluxo_projetado=round(dpa_atual, 4),
                valor_presente=round(pv, 4),
                extras={
                    "lpa_projetado": round(lpa_atual, 4),
                    "vpa_projetado": round(vpa_atual, 4),
                    "roe_implicito_pct": round(roe_implicito_t, 2),
                },
            )
        )

    lpa_terminal = max(lpa_atual * (1.0 + g_perp_dec), vpa_atual * roe_dec)
    dpa_terminal = lpa_terminal * float(payout_sustentavel_perp_dec)
    valor_terminal_dpa = dpa_terminal / (ke_dec - g_perp_dec)
    vp_terminal_dpa = valor_terminal_dpa / ((1.0 + ke_dec) ** len(taxas))
    preco_justo_ddm = soma_pv_dpa + vp_terminal_dpa

    return CleanSurplusDDMResult(
        projecoes=projecoes,
        soma_pv_dpa=soma_pv_dpa,
        vp_terminal_dpa=vp_terminal_dpa,
        preco_justo_ddm=preco_justo_ddm,
    )


def _compute_saude_year(
    *,
    mode: Literal["base", "explicit", "terminal"],
    rec_base: float,
    rec_ref: float,
    g_dec: float,
    margem_op_dec: float,
    ganhos_float_base: float,
    juros_base: float,
    ir_dec: float,
    k_ans_dec: float,
    payout_dec: float,
    rf_nominal_dec: float,
    reserva_livre_acumulada: float,
    reinvestir_retencao_voluntaria_no_float: bool,
) -> tuple[float, float, float, float, float, float, float]:
    """Calcula um ano de Saúde ANS (Base, Explícito ou Terminal) sob RN 569/2022.

    Retorna `(rec_t, delta_rec_t, retencao_ans_t, lucro_liq_t, lucro_dist_t, proventos_t, retencao_voluntaria_t)`.
    """
    if mode == "base":
        rec_t = rec_ref
        delta_rec_t = max(0.0, rec_ref * (g_dec / (1.0 + g_dec))) if (1.0 + g_dec) > 0 else 0.0
        ganhos_float_op_t = ganhos_float_base
        rendimento_reserva_t = 0.0
        juros_t = juros_base
    elif mode == "explicit":
        rec_t = rec_ref * (1.0 + g_dec)
        delta_rec_t = max(0.0, rec_t - rec_ref)
        ganhos_float_op_t = ganhos_float_base * (rec_t / rec_base) if rec_base > 0 else ganhos_float_base
        rendimento_reserva_t = (
            reserva_livre_acumulada * rf_nominal_dec if reinvestir_retencao_voluntaria_no_float else 0.0
        )
        juros_t = juros_base
    else:
        rec_t = rec_ref * (1.0 + g_dec)
        delta_rec_t = max(0.0, rec_ref * g_dec)
        ganhos_float_op_t = ganhos_float_base * (rec_t / rec_base) if rec_base > 0 else ganhos_float_base
        rendimento_reserva_t = (
            reserva_livre_acumulada * rf_nominal_dec if reinvestir_retencao_voluntaria_no_float else 0.0
        )
        juros_t = juros_base * (1.0 + g_dec)

    retencao_ans_t = delta_rec_t * k_ans_dec
    ebit_t = rec_t * margem_op_dec
    ganhos_float_t = ganhos_float_op_t + rendimento_reserva_t
    rf_t = ganhos_float_t - juros_t
    lair_t = ebit_t + rf_t
    ir_t = max(0.0, lair_t * ir_dec)
    lucro_liq_t = lair_t - ir_t
    lucro_dist_t = max(0.0, lucro_liq_t - retencao_ans_t)

    if mode == "terminal":
        proventos_t = lucro_dist_t if reinvestir_retencao_voluntaria_no_float else (lucro_dist_t * payout_dec)
        retencao_voluntaria_t = 0.0
    else:
        proventos_t = lucro_dist_t * payout_dec
        retencao_voluntaria_t = lucro_dist_t * (1.0 - payout_dec)

    return rec_t, delta_rec_t, retencao_ans_t, lucro_liq_t, lucro_dist_t, proventos_t, retencao_voluntaria_t


def project_saude_ans_ddm(
    req: SaudeInput,
    params: SaudeEffectiveParams,
) -> SaudeDDMResult:
    """Executa DDM Regulatório ANS (RN 569/2022) usando `_compute_saude_year` para Base, Explícitos e Terminal."""
    ke_dec = params.ke_efetivo / 100.0
    g_perp_dec = params.cresc_perp_efetivo / 100.0
    rec_base = float(req.receita_liquida)
    mlr_dec = float(req.sinistralidade_mlr_pct) / 100.0
    desp_dec = float(req.despesas_adm_comerciais_pct) / 100.0
    margem_op_dec = 1.0 - mlr_dec - desp_dec

    ganhos_float_base = float(req.ganhos_float)
    juros_base = float(req.despesas_juros_fixa)
    ir_dec = float(req.aliquota_ir_csll_pct) / 100.0
    k_ans_dec = float(req.exigencia_capital_ans_pct) / 100.0
    payout_dec = float(req.payout_sustentavel_pct) / 100.0
    num_acoes = float(req.num_acoes)

    taxas = (
        [float(t) for t in req.taxas_crescimento_receita]
        if req.taxas_crescimento_receita
        else [params.cresc_perp_efetivo] * 5
    )

    g_base_dec = float(taxas[0]) / 100.0 if taxas else g_perp_dec
    _, _, retencao_ans_base, lucro_liq_base, lucro_dist_base, proventos_base, _ = _compute_saude_year(
        mode="base",
        rec_base=rec_base,
        rec_ref=rec_base,
        g_dec=g_base_dec,
        margem_op_dec=margem_op_dec,
        ganhos_float_base=ganhos_float_base,
        juros_base=juros_base,
        ir_dec=ir_dec,
        k_ans_dec=k_ans_dec,
        payout_dec=payout_dec,
        rf_nominal_dec=params.rf_nominal_dec,
        reserva_livre_acumulada=0.0,
        reinvestir_retencao_voluntaria_no_float=req.reinvestir_retencao_voluntaria_no_float,
    )
    dpa_base = proventos_base / num_acoes

    rec_ant = rec_base
    reserva_livre_acumulada = 0.0
    soma_pv = 0.0
    projecoes: list[ProjectionYear] = []

    for t, taxa in enumerate(taxas, start=1):
        g_dec = float(taxa) / 100.0
        rec_t, delta_rec_t, retencao_ans_t, _, lucro_dist_t, proventos_t, retencao_voluntaria_t = _compute_saude_year(
            mode="explicit",
            rec_base=rec_base,
            rec_ref=rec_ant,
            g_dec=g_dec,
            margem_op_dec=margem_op_dec,
            ganhos_float_base=ganhos_float_base,
            juros_base=juros_base,
            ir_dec=ir_dec,
            k_ans_dec=k_ans_dec,
            payout_dec=payout_dec,
            rf_nominal_dec=params.rf_nominal_dec,
            reserva_livre_acumulada=reserva_livre_acumulada,
            reinvestir_retencao_voluntaria_no_float=req.reinvestir_retencao_voluntaria_no_float,
        )
        if req.reinvestir_retencao_voluntaria_no_float:
            reserva_livre_acumulada += retencao_voluntaria_t

        dpa_t = proventos_t / num_acoes
        pv = dpa_t / ((1.0 + ke_dec) ** t)
        soma_pv += pv

        projecoes.append(
            ProjectionYear(
                ano=t,
                crescimento_pct=round(float(taxa), 2),
                fluxo_projetado=round(dpa_t, 4),
                valor_presente=round(pv, 4),
                extras={
                    "proventos_totais_mi": round(proventos_t, 2),
                    "receita_projetada_mi": round(rec_t, 2),
                    "delta_receita_mi": round(delta_rec_t, 2),
                    "retencao_solvencia_ans_mi": round(retencao_ans_t, 2),
                    "lucro_distribuivel_mi": round(lucro_dist_t, 2),
                    "reserva_livre_acumulada_mi": round(reserva_livre_acumulada, 2),
                },
            )
        )
        rec_ant = rec_t

    _, _, _, _, lucro_dist_term, proventos_term, _ = _compute_saude_year(
        mode="terminal",
        rec_base=rec_base,
        rec_ref=rec_ant,
        g_dec=g_perp_dec,
        margem_op_dec=margem_op_dec,
        ganhos_float_base=ganhos_float_base,
        juros_base=juros_base,
        ir_dec=ir_dec,
        k_ans_dec=k_ans_dec,
        payout_dec=payout_dec,
        rf_nominal_dec=params.rf_nominal_dec,
        reserva_livre_acumulada=reserva_livre_acumulada,
        reinvestir_retencao_voluntaria_no_float=req.reinvestir_retencao_voluntaria_no_float,
    )
    dpa_terminal = proventos_term / num_acoes
    valor_terminal_dpa = dpa_terminal / (ke_dec - g_perp_dec)
    vp_terminal = valor_terminal_dpa / ((1.0 + ke_dec) ** len(taxas))

    preco_justo = max(0.0, soma_pv + vp_terminal)

    return SaudeDDMResult(
        projecoes=projecoes,
        soma_pv=soma_pv,
        vp_terminal=vp_terminal,
        preco_justo=preco_justo,
        lucro_liquido_base_mi=lucro_liq_base,
        retencao_ans_base_mi=retencao_ans_base,
        lucro_distribuivel_base_mi=lucro_dist_base,
        proventos_base_mi=proventos_base,
        dpa_base=dpa_base,
        reserva_livre_acumulada_mi=reserva_livre_acumulada,
        fcfe_regulatorio_terminal_mi=lucro_dist_term,
        dpa_terminal=dpa_terminal,
        taxas_efetivas=taxas,
    )
