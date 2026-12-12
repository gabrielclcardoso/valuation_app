"""Testes dos pipelines composicionais de valuation (DCF, Financials, Holding SOTP, Saúde ANS)."""

from pathlib import Path

import pytest

from valuation_engine.io import save_valuation_json
from valuation_engine.pipelines import (
    run_dcf,
    run_financials,
    run_holding,
    run_saude,
    run_valuation,
    validate_dcf,
    validate_financials,
    validate_holding,
    validate_saude,
    validate_valuation_request,
)
from valuation_engine.schemas import (
    AuditMetadata,
    BlindValuationRef,
    ConcessionConfig,
    DCFDetails,
    DCFInput,
    FCFFComponents,
    FinancialsDetails,
    FinancialsInput,
    GrowthContextInput,
    HoldingDetails,
    HoldingInput,
    HoldingStakeInput,
    QuasiDebtInput,
    SaudeDetails,
    SaudeInput,
    TelecomGuardrailInput,
    ValidationOnlyResult,
    ValuationResult,
)

AUDIT_OK = AuditMetadata(
    ano_base=2025,
    trimestre_itr=4,
    fonte_evidencia="CVM DFP 2025",
    empresa="Empresa Teste",
    setor="Utilities",
)


class TestDCFPipeline:
    def test_dcf_quasi_debt_and_regulatory_asset(self):
        req = DCFInput(
            ticker="sapr4",
            fclf_inicial=600.0,
            taxas_crescimento=[6.0, 5.0, 4.0],
            wacc=12.0,
            cresc_perp=3.0,
            divida=QuasiDebtInput(
                divida_financeira_liquida=2000.0,
                passivos_contingentes=1000.0,
                outros_passivos=500.0,
                pct_contingencia_dedutivel=100.0,
            ),
            num_acoes=1000.0,
            margem_seguranca=20.0,
            dpa_projetado=0.50,
            ntnb=6.0,
            audit=AUDIT_OK,
        )
        res = run_dcf(req, reference_year=2026)
        assert isinstance(res, ValuationResult)
        assert isinstance(res.detalhes, DCFDetails)
        assert res.ticker == "SAPR4"
        assert res.detalhes.divida.passivos_contingentes_bruto == 1000.0
        assert res.detalhes.divida.passivos_contingentes_liquidos == 660.0
        assert res.detalhes.divida.outros_passivos_nao_dedutiveis == 500.0
        assert res.detalhes.divida.divida_total_ajustada == 3160.0
        assert res.projecoes[0].extras == {}
        assert res.bazin is not None
        assert len(res.cenarios) == 2
        assert res.cenarios[0].preco_justo > res.cenarios[1].preco_justo
        assert res.preco_justo == res.cenarios[1].preco_justo

    def test_dcf_finite_concession_and_j_curve(self):
        req_j = DCFInput(
            ticker="SBSP3",
            fluxos_explicitos=[-500.0, -200.0, 300.0, 800.0, 1200.0],
            wacc=11.5,
            cresc_perp=3.5,
            divida=QuasiDebtInput(divida_financeira_liquida=3000.0),
            num_acoes=683.5,
            ntnb=6.0,
            growth_context=GrowthContextInput(decomposicao_g1=(3.5, 1.5, 1.0)),
            audit=AUDIT_OK,
        )
        res_j = run_valuation(req_j, reference_year=2026)
        assert len(res_j.projecoes) == 5
        assert res_j.projecoes[0].fluxo_projetado == -500.0
        assert res_j.projecoes[4].fluxo_projetado == 1200.0
        assert res_j.detalhes.terminal.fluxo_terminal == 1242.0  # type: ignore[union-attr]
        assert res_j.growth_validation is not None
        assert res_j.growth_validation.decomposicao_g1 is not None
        assert res_j.growth_validation.decomposicao_g1.soma == 6.0

        req_conc = DCFInput(
            ticker="CCRO3",
            fclf_inicial=1000.0,
            taxas_crescimento=[4.0, 4.0, 4.0, 4.0, 4.0],
            wacc=11.5,
            cresc_perp=3.5,
            concessao=ConcessionConfig(prazo_concessao_anos=3, rab_indenizavel_mi=1000.0),
            num_acoes=1000.0,
            audit=AUDIT_OK,
        )
        res_conc = run_dcf(req_conc, reference_year=2026)
        assert len(res_conc.projecoes) == 3
        assert res_conc.detalhes.terminal.fator_anuidade_finita == 0.0  # type: ignore[union-attr]

    def test_dcf_fcff_components_telecom_capex_and_validation_only(self):
        req = DCFInput(
            ticker="TIMS3",
            fcff_componentes=FCFFComponents(
                fco=10000.0,
                juros_pagos=1000.0,
                capex_projetado=4000.0,
                juros_pagos_no_fco=True,
            ),
            taxas_crescimento=[4.5, 4.0, 3.5],
            wacc=12.0,
            cresc_perp=3.5,
            divida=QuasiDebtInput(divida_financeira_liquida=2000.0),
            num_acoes=2400.0,
            telecom=TelecomGuardrailInput(
                ifrs16_expurgado=True,
                capex_minimo_historico=4500.0,
                normalizar_capex_fluxo=True,
            ),
            growth_context=GrowthContextInput(
                historico_fcf=[5000.0, 5600.0, 6160.0],
                market_share_dinamica="estavel",
                decomposicao_g1=(3.5, 0.5, 0.5),
            ),
            audit=AuditMetadata(
                ano_base=2025,
                trimestre_itr=4,
                empresa="TIM S.A.",
                setor="Telecomunicações",
            ),
        )
        val = validate_dcf(req, reference_year=2026)
        assert isinstance(val, ValidationOnlyResult)
        assert val.resumo_normalizacao["fclf_inicial_efetivo"] == 6160.0
        assert val.resumo_normalizacao["deficit_capex"] == 500.0
        assert "preco_justo" not in val.resumo_normalizacao
        assert "enterprise_value" not in val.resumo_normalizacao
        assert "equity_value" not in val.resumo_normalizacao

        res = run_dcf(req, reference_year=2026)
        assert res.detalhes.fclf_inicial_efetivo == 6160.0  # type: ignore[union-attr]
        assert res.detalhes.deficit_capex == 500.0  # type: ignore[union-attr]

    def test_recency_audit_toggle(self):
        req_no_audit = DCFInput(
            ticker="WEGE3",
            fclf_inicial=5000.0,
            taxas_crescimento=[8.0, 6.0, 4.0],
            wacc=12.0,
            cresc_perp=4.0,
            num_acoes=4190.0,
        )
        with pytest.raises(ValueError, match="TRAVA DE SEGURANÇA"):
            run_valuation(req_no_audit, enforce_recency_audit=True, reference_year=2026)

        res = run_valuation(req_no_audit, enforce_recency_audit=False)
        assert res.audit is None
        assert res.preco_justo > 0


class TestFinancialsPipeline:
    def test_financials_gordon_and_clean_surplus_ddm_parity(self):
        req_gordon = FinancialsInput(
            ticker="BBAS3",
            tipo="banco",
            vpa=30.0,
            roe=20.0,
            ke=14.0,
            cresc_perp=4.0,
            payout=40.0,
            num_acoes=2800.0,
            audit=AUDIT_OK,
        )
        res_g = run_financials(req_gordon, reference_year=2026)
        assert isinstance(res_g.detalhes, FinancialsDetails)
        assert res_g.preco_justo == 48.0
        assert res_g.preco_teto == 38.4
        assert res_g.detalhes.p_vp_justo_gordon == 1.6
        assert res_g.detalhes.payout_sustentavel_teorico_pct == 80.0
        assert res_g.detalhes.dpa_ano_base == 2.40
        assert res_g.projecoes == []

        req_ddm = FinancialsInput(
            ticker="ITUB4",
            tipo="banco",
            vpa=30.0,
            roe=20.0,
            ke=14.0,
            cresc_perp=4.0,
            payout=80.0,
            taxas_crescimento_dpa=[4.0, 4.0, 4.0, 4.0, 4.0],
            alinhar_dpa_base_ano1=True,
            num_acoes=9800.0,
            audit=AUDIT_OK,
        )
        res_ddm = run_valuation(req_ddm, reference_year=2026)
        assert res_ddm.preco_justo == 48.0
        assert len(res_ddm.projecoes) == 5
        assert res_ddm.projecoes[0].fluxo_projetado == 4.8
        assert res_ddm.projecoes[0].extras["vpa_projetado"] == 31.20
        assert set(res_ddm.projecoes[0].extras.keys()) == {
            "lpa_projetado",
            "vpa_projetado",
            "roe_implicito_pct",
        }

    def test_financials_rounds_preco_justo_before_margin_of_safety(self):
        # P/VP = (20 - 4) / (13 - 4) = 16 / 9; preco_justo_adotado = 20 * 16 / 9 = 35.5555...
        # Arredondando primeiro: 35.56 * 0.80 = 28.448 -> 28.45
        # Sem arredondar primeiro: 35.5555... * 0.80 = 28.4444... -> 28.44
        req = FinancialsInput(
            ticker="ITUB4",
            vpa=20.0,
            roe=20.0,
            ke=13.0,
            cresc_perp=4.0,
            payout=50.0,
            num_acoes=9000.0,
            margem_seguranca=20.0,
            audit=AUDIT_OK,
        )
        res = run_financials(req, reference_year=2026)
        assert res.preco_justo == 35.56
        assert res.preco_teto == 28.45

    def test_validate_financials_blind_and_gradual_penalties(self):
        req = FinancialsInput(
            ticker="BBSE3",
            tipo="seguradora",
            ntnb=7.0,
            vpa=4.60,
            roe=32.0,
            ke=10.0,
            cresc_perp=5.0,
            prazo_acordo_anos=8.5,
            num_acoes=3000.0,
            audit=AUDIT_OK,
        )
        val = validate_valuation_request(req, reference_year=2026)
        assert val.resumo_normalizacao["ke_efetivo"] == 12.75
        assert val.resumo_normalizacao["cresc_perp_efetivo"] == 4.5
        assert val.resumo_normalizacao["margem_seguranca_efetiva"] == 23.0
        for forbidden in ("preco_justo", "p_vp_justo_gordon", "p_l_justo_implicito", "dividend_yield_justo_pct"):
            assert forbidden not in val.resumo_normalizacao


class TestHoldingPipeline:
    def test_holding_blind_ref_and_validate_holding_strict_blind_mode(self, tmp_path: Path):
        sub_req = FinancialsInput(
            ticker="ITUB4",
            vpa=20.0,
            roe=20.0,
            ke=13.0,
            cresc_perp=4.0,
            num_acoes=9000.0,
            audit=AUDIT_OK,
        )
        sub_res = run_financials(sub_req, reference_year=2026)
        sub_path = save_valuation_json(sub_res, tmp_path / "ITUB4_valuation.json")

        h_req = HoldingInput(
            ticker="ITSA4",
            ntnb=7.0,
            participacoes=[
                HoldingStakeInput(
                    nome="Itaú Unibanco",
                    ticker="ITUB4",
                    quantidade_acoes=3500.0,
                    preco_mercado=34.0,
                    valuation_ref=BlindValuationRef(valuation_json_path=str(sub_path)),
                    dpa_esperado=2.40,
                )
            ],
            divida_liquida_holding=3000.0,
            num_acoes_holding=10300.0,
            despesas_adm_holding=120.0,
            ke_holding=10.0,
            pct_jcp=50.0,
            audit=AUDIT_OK,
        )

        val = validate_holding(h_req, reference_year=2026)
        assert val.resumo_normalizacao["qtd_participacoes"] == 1
        assert val.resumo_normalizacao["qtd_refs_cegas"] == 1
        assert val.resumo_normalizacao["ke_holding_efetivo"] == 12.75
        for forbidden in (
            "preco_justo_intrinseco",
            "valor_intrinseco_bruto_mi",
            "total_intrinseco_bruto_mi",
            "total_mercado_bruto_mi",
            "nav_mercado_liquido_mi",
            "nav_intrinseco_liquido_mi",
        ):
            assert forbidden not in val.resumo_normalizacao

        res = run_holding(h_req, reference_year=2026)
        assert isinstance(res.detalhes, HoldingDetails)
        assert res.taxa_desconto_efetiva == 12.75
        assert res.projecoes == []
        assert res.detalhes.participacoes[0].fonte_preco_intrinseco == "valuation_ref"
        assert res.detalhes.participacoes[0].preco_justo_intrinseco == sub_res.preco_justo
        assert len(res.cenarios) == 2

    def test_validate_holding_rejects_missing_or_invalid_blind_ref(self, tmp_path: Path):
        missing_ref = HoldingInput(
            ticker="ITSA4",
            participacoes=[
                HoldingStakeInput(
                    nome="Itaú",
                    ticker="ITUB4",
                    quantidade_acoes=100.0,
                    preco_mercado=30.0,
                    valuation_ref=BlindValuationRef(valuation_json_path=str(tmp_path / "missing.json")),
                )
            ],
            divida_liquida_holding=0.0,
            num_acoes_holding=100.0,
            audit=AUDIT_OK,
        )
        with pytest.raises(ValueError, match="Falha ao carregar valuation_ref"):
            validate_holding(missing_ref, reference_year=2026)

        bad_json = tmp_path / "bad.json"
        bad_json.write_text('{"not": "valid"}', encoding="utf-8")
        invalid_ref = HoldingInput(
            ticker="ITSA4",
            participacoes=[
                HoldingStakeInput(
                    nome="Itaú",
                    ticker="ITUB4",
                    quantidade_acoes=100.0,
                    preco_mercado=30.0,
                    valuation_ref=BlindValuationRef(valuation_json_path=str(bad_json)),
                )
            ],
            divida_liquida_holding=0.0,
            num_acoes_holding=100.0,
            audit=AUDIT_OK,
        )
        with pytest.raises(ValueError, match="Falha ao carregar valuation_ref"):
            validate_holding(invalid_ref, reference_year=2026)


class TestSaudePipeline:
    def test_saude_rn569_net_debt_zero_and_projection_extras(self):
        req_base = SaudeInput(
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
            num_acoes=500.0,
            divida_liquida=0.0,
            ntnb=6.0,
            audit=AUDIT_OK,
        )
        req_alav = req_base.model_copy(update={"divida_liquida": 2500.0})

        val = validate_saude(req_alav, reference_year=2026)
        assert val.resumo_normalizacao["divida_liquida_deduzida_mi"] == 0.0

        res_base = run_saude(req_base, reference_year=2026)
        res_alav = run_valuation(req_alav.model_dump(), reference_year=2026)
        assert isinstance(res_base.detalhes, SaudeDetails)
        assert res_base.detalhes.divida_liquida_deduzida_mi == 0.0
        assert res_alav.detalhes.divida_liquida_deduzida_mi == 0.0  # type: ignore[union-attr]
        assert res_base.preco_justo == res_alav.preco_justo
        assert res_base.detalhes.retencao_reserva_solvencia_ans_mi == 18.18
        assert set(res_base.projecoes[0].extras.keys()) == {
            "proventos_totais_mi",
            "receita_projetada_mi",
            "delta_receita_mi",
            "retencao_solvencia_ans_mi",
            "lucro_distribuivel_mi",
            "reserva_livre_acumulada_mi",
        }


class TestAliquotaIrrfJcpAcrossPipelines:
    @pytest.mark.parametrize(
        ("irrf_rate", "expected_factor"),
        [
            (None, 0.85),  # default backward-compatible 15.0%
            (20.0, 0.80),
            (0.0, 1.00),
        ],
    )
    def test_aliquota_irrf_jcp_all_four_models(self, irrf_rate: float | None, expected_factor: float):
        extra = {} if irrf_rate is None else {"aliquota_irrf_jcp": irrf_rate}
        expected_rate = 15.0 if irrf_rate is None else irrf_rate

        # 1. DCF FCFF
        res_dcf = run_dcf(
            DCFInput(
                ticker="SAPR4",
                fclf_inicial=600.0,
                taxas_crescimento=[5.0, 4.0],
                wacc=12.0,
                cresc_perp=3.5,
                num_acoes=1000.0,
                dpa_projetado=1.00,
                pct_jcp=100.0,
                audit=AUDIT_OK,
                **extra,  # type: ignore[arg-type]
            ),
            reference_year=2026,
        )
        assert res_dcf.inputs.aliquota_irrf_jcp == expected_rate  # type: ignore[union-attr]
        assert res_dcf.bazin is not None
        assert res_dcf.bazin.dpa_liquido == pytest.approx(round(1.00 * expected_factor, 4))
        assert res_dcf.bazin.preco_teto_bazin_6pct == round((1.00 * expected_factor) / 0.06, 2)

        # 2. Financials (Gordon DDM)
        res_fin = run_financials(
            FinancialsInput(
                ticker="ITUB4",
                tipo="banco",
                vpa=20.0,
                roe=20.0,
                ke=14.0,
                cresc_perp=4.0,
                payout=50.0,
                num_acoes=9800.0,
                pct_jcp=100.0,
                audit=AUDIT_OK,
                **extra,  # type: ignore[arg-type]
            ),
            reference_year=2026,
        )
        assert res_fin.inputs.aliquota_irrf_jcp == expected_rate  # type: ignore[union-attr]
        assert res_fin.bazin is not None
        assert res_fin.bazin.dpa_liquido == pytest.approx(round(2.00 * expected_factor, 4))
        assert res_fin.bazin.preco_teto_bazin_6pct == round((2.00 * expected_factor) / 0.06, 2)

        # 3. Holding SOTP
        res_hold = run_holding(
            HoldingInput(
                ticker="ITSA4",
                participacoes=[
                    HoldingStakeInput(
                        nome="Itaú",
                        ticker="ITUB4",
                        quantidade_acoes=3500.0,
                        preco_mercado=34.0,
                        preco_justo_intrinseco=40.0,
                        dpa_esperado=2.00,
                    )
                ],
                divida_liquida_holding=1000.0,
                num_acoes_holding=10300.0,
                dpa_projetado_holding=1.00,
                pct_jcp=100.0,
                audit=AUDIT_OK,
                **extra,  # type: ignore[arg-type]
            ),
            reference_year=2026,
        )
        assert res_hold.inputs.aliquota_irrf_jcp == expected_rate  # type: ignore[union-attr]
        assert res_hold.bazin is not None
        assert res_hold.bazin.dpa_liquido == pytest.approx(round(1.00 * expected_factor, 4))
        assert res_hold.bazin.preco_teto_bazin_6pct == round((1.00 * expected_factor) / 0.06, 2)

        # 4. Saúde ANS
        res_saude = run_saude(
            SaudeInput(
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
                num_acoes=500.0,
                pct_jcp=100.0,
                audit=AUDIT_OK,
                **extra,  # type: ignore[arg-type]
            ),
            reference_year=2026,
        )
        assert res_saude.inputs.aliquota_irrf_jcp == expected_rate  # type: ignore[union-attr]
        assert res_saude.bazin is not None
        dpa_base = res_saude.detalhes.dpa_ano_base  # type: ignore[union-attr]
        assert res_saude.bazin.dpa_liquido == pytest.approx(round(dpa_base * expected_factor, 4), abs=1e-4)
        assert res_saude.bazin.preco_teto_bazin_6pct == round(res_saude.bazin.dpa_liquido / 0.06, 2)
