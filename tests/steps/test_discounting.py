"""Testes unitários para projeção temporal, valor terminal, Gordon, Clean Surplus DDM e Saúde ANS."""

import pytest

from valuation_engine.schemas.inputs import SaudeInput
from valuation_engine.steps.discounting import (
    _compute_saude_year,
    calculate_finite_concession_terminal,
    calculate_gordon_pvp,
    calculate_terminal_perpetuity,
    project_by_growth_rates,
    project_clean_surplus_ddm,
    project_explicit_flows,
    project_saude_ans_ddm,
)
from valuation_engine.steps.guardrails import apply_saude_guardrails


class TestDCFDiscounting:
    def test_project_by_growth_rates_and_perpetuity(self):
        projs, soma_pv, fcf_ultimo = project_by_growth_rates(1000.0, [5.0, 4.0], wacc_dec=0.12)
        assert len(projs) == 2
        assert projs[0].fluxo_projetado == 1050.0
        assert projs[1].fluxo_projetado == 1092.0
        assert fcf_ultimo == pytest.approx(1092.0)
        assert soma_pv == pytest.approx(1050.0 / 1.12 + 1092.0 / (1.12**2))

        term = calculate_terminal_perpetuity(fcf_ultimo, wacc_dec=0.12, g_perp_dec=0.035, periodo_explicito=2)
        expected_fcf_t = 1092.0 * 1.035
        expected_vt = expected_fcf_t / (0.12 - 0.035)
        assert term.fluxo_terminal == round(expected_fcf_t, 2)
        assert term.valor_terminal_bruto == round(expected_vt, 2)
        assert term.vp_terminal == round(expected_vt / (1.12**2), 2)
        assert term.fator_anuidade_finita is None

    def test_project_explicit_flows_j_curve(self):
        projs, soma_pv, fcf_ultimo = project_explicit_flows([-500.0, -200.0, 300.0, 1200.0], wacc_dec=0.115)
        assert len(projs) == 4
        assert projs[0].crescimento_pct == 0.0
        assert projs[2].crescimento_pct == 0.0  # prev_fcf <= 0
        assert projs[3].crescimento_pct == 300.0  # 300 -> 1200
        assert fcf_ultimo == 1200.0
        assert soma_pv < 1200.0

    def test_finite_concession_terminal_and_rab(self):
        term = calculate_finite_concession_terminal(
            fcf_ultimo_ano=1000.0 * (1.04**5),
            wacc_dec=0.115,
            g_perp_dec=0.035,
            periodo_explicito=5,
            prazo_concessao_anos=20,
            rab_indenizavel_mi=1000.0,
            ipca_ref_dec=0.035,
        )
        fator_esp = 1.0 - ((1.035 / 1.115) ** 15)
        vp_rab_esp = (1000.0 * (1.035**20)) / (1.115**15)
        assert term.fator_anuidade_finita == pytest.approx(fator_esp, abs=1e-6)
        assert term.vp_rab_indenizavel_em_t_mi == round(vp_rab_esp, 2)

        # Quando anos_remanescentes == 0
        term_zero = calculate_finite_concession_terminal(
            fcf_ultimo_ano=1000.0,
            wacc_dec=0.115,
            g_perp_dec=0.035,
            periodo_explicito=5,
            prazo_concessao_anos=5,
            rab_indenizavel_mi=500.0,
            ipca_ref_dec=0.035,
        )
        assert term_zero.fator_anuidade_finita == 0.0
        assert term_zero.vp_rab_indenizavel_em_t_mi == round(500.0 * (1.035**5), 2)


class TestGordonAndCleanSurplusDDM:
    def test_gordon_pvp_and_dpa_base_priority(self):
        g_payout = calculate_gordon_pvp(vpa=30.0, roe_pct=20.0, ke_pct=14.0, cresc_perp_pct=4.0, payout_pct=40.0)
        assert g_payout.p_vp_justo == pytest.approx(1.6)
        assert g_payout.preco_justo_gordon == pytest.approx(48.0)
        assert g_payout.dpa_base == pytest.approx(2.4)
        assert g_payout.payout_sustentavel_teorico_pct == pytest.approx(80.0)

        g_dpa = calculate_gordon_pvp(
            vpa=30.0, roe_pct=20.0, ke_pct=14.0, cresc_perp_pct=4.0, payout_pct=40.0, dpa_projetado=3.0
        )
        assert g_dpa.dpa_base == 3.0
        assert g_dpa.payout_efetivo_pct == pytest.approx(50.0)

        g_none_payout = calculate_gordon_pvp(vpa=30.0, roe_pct=20.0, ke_pct=14.0, cresc_perp_pct=4.0, payout_pct=None)
        assert g_none_payout.dpa_base == pytest.approx(4.8)

    def test_clean_surplus_ddm_steady_state_matches_gordon(self):
        g = calculate_gordon_pvp(vpa=30.0, roe_pct=20.0, ke_pct=14.0, cresc_perp_pct=4.0, payout_pct=80.0)
        ddm = project_clean_surplus_ddm(
            vpa=30.0,
            roe_pct=20.0,
            ke_pct=14.0,
            cresc_perp_pct=4.0,
            dpa_base=g.dpa_base,
            lpa_teorico=g.lpa_teorico,
            payout_sustentavel_perp_dec=g.payout_sustentavel_perp_dec,
            taxas_crescimento_dpa=[4.0, 4.0, 4.0, 4.0, 4.0],
            alinhar_dpa_base_ano1=True,
        )
        assert round(ddm.preco_justo_ddm, 2) == 48.00
        assert ddm.projecoes[0].fluxo_projetado == 4.8
        assert ddm.projecoes[0].extras["vpa_projetado"] == 31.20
        assert ddm.projecoes[0].extras["lpa_projetado"] == 6.0
        assert ddm.projecoes[0].extras["roe_implicito_pct"] == 20.0


class TestSaudeANS:
    def test_saude_rn569_base_explicit_terminal_and_reinvestment(self):
        req_reinv = SaudeInput(
            ticker="ODPV3",
            receita_liquida=2000.0,
            sinistralidade_mlr_pct=70.0,
            despesas_adm_comerciais_pct=12.0,
            ganhos_float=40.0,
            despesas_juros_fixa=10.0,
            exigencia_capital_ans_pct=10.0,
            payout_sustentavel_pct=60.0,
            ke=13.0,
            cresc_perp=3.5,
            taxas_crescimento_receita=[10.0, 8.0, 6.0, 5.0, 4.0],
            reinvestir_retencao_voluntaria_no_float=True,
            num_acoes=500.0,
            ntnb=6.0,
        )
        params = apply_saude_guardrails(req_reinv)
        res_reinv = project_saude_ans_ddm(req_reinv, params)

        # Ano Base: 2000 * (0.10 / 1.10) * 0.10 = 18.1818...
        assert round(res_reinv.retencao_ans_base_mi, 2) == 18.18
        assert res_reinv.reserva_livre_acumulada_mi > 0.0
        assert len(res_reinv.projecoes) == 5
        assert "proventos_totais_mi" in res_reinv.projecoes[0].extras
        assert "reserva_livre_acumulada_mi" in res_reinv.projecoes[0].extras

        req_no_reinv = req_reinv.model_copy(update={"reinvestir_retencao_voluntaria_no_float": False})
        res_no_reinv = project_saude_ans_ddm(req_no_reinv, params)
        assert res_no_reinv.reserva_livre_acumulada_mi == 0.0
        assert res_reinv.preco_justo > res_no_reinv.preco_justo

    def test_compute_saude_year_terminal_interest_scales(self):
        _, _, _, _, lucro_dist_exp, _, _ = _compute_saude_year(
            mode="explicit",
            rec_base=1000.0,
            rec_ref=1000.0,
            g_dec=0.04,
            margem_op_dec=0.15,
            ganhos_float_base=50.0,
            juros_base=10.0,
            ir_dec=0.34,
            k_ans_dec=0.10,
            payout_dec=0.60,
            rf_nominal_dec=0.0971,
            reserva_livre_acumulada=0.0,
            reinvestir_retencao_voluntaria_no_float=True,
        )
        _, _, _, _, lucro_dist_term, prov_term, _ = _compute_saude_year(
            mode="terminal",
            rec_base=1000.0,
            rec_ref=1000.0,
            g_dec=0.04,
            margem_op_dec=0.15,
            ganhos_float_base=50.0,
            juros_base=10.0,
            ir_dec=0.34,
            k_ans_dec=0.10,
            payout_dec=0.60,
            rf_nominal_dec=0.0971,
            reserva_livre_acumulada=0.0,
            reinvestir_retencao_voluntaria_no_float=True,
        )
        # Juros no terminal sobem de 10.0 para 10.4 -> lucro menor em 0.4 * (1 - 0.34) = 0.264
        assert lucro_dist_exp - lucro_dist_term == pytest.approx(0.264)
        assert prov_term == pytest.approx(lucro_dist_term)
