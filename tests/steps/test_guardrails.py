"""Testes unitários para os guardrails dos 4 modelos de valuation."""

import pytest

from valuation_engine.schemas.common import AuditMetadata
from valuation_engine.schemas.inputs import (
    ConcessionConfig,
    DCFInput,
    FinancialsInput,
    GrowthContextInput,
    HoldingInput,
    HoldingStakeInput,
    QuasiDebtInput,
    SaudeInput,
    TelecomGuardrailInput,
)
from valuation_engine.steps.guardrails import (
    apply_dcf_guardrails,
    apply_financials_guardrails,
    apply_holding_guardrails,
    apply_saude_guardrails,
)


class TestDCFGuardrails:
    def test_fisher_floor_without_and_with_tax_shield(self):
        # NTN-B 7.0%, IPCA 3.5% -> Rf_nom = 10.745%; sem alavancagem ótima piso = 12.245%
        req_plain = DCFInput(
            ticker="SAPR4",
            fclf_inicial=500.0,
            taxas_crescimento=[4.0],
            wacc=10.0,
            cresc_perp=3.5,
            num_acoes=100.0,
            ntnb=7.0,
        )
        eff_plain = apply_dcf_guardrails(req_plain)
        assert round(eff_plain.wacc_efetivo, 2) == 12.25
        assert len(eff_plain.report.ajustes) == 1
        assert eff_plain.report.ajustes[0].campo == "wacc"

        # Com alavancagem ótima 50% e IR 34% (lido de req.divida.aliquota_ir_csll): piso = 10.49835%
        req_shield = DCFInput(
            ticker="TAEE11",
            fclf_inicial=1500.0,
            taxas_crescimento=[4.0, 3.5],
            wacc=11.0,
            cresc_perp=3.5,
            ntnb=7.0,
            alavancagem_otima_pct=50.0,
            divida=QuasiDebtInput(divida_financeira_liquida=8000.0, aliquota_ir_csll=34.0),
            num_acoes=344.5,
        )
        eff_shield = apply_dcf_guardrails(req_shield)
        assert eff_shield.wacc_efetivo == 11.0
        assert eff_shield.tax_rate == pytest.approx(0.34)

    def test_g_perp_cap_uses_decomposicao_ipca(self):
        req = DCFInput(
            ticker="WEGE3",
            fclf_inicial=1000.0,
            taxas_crescimento=[6.0, 5.0],
            wacc=13.0,
            cresc_perp=6.0,
            growth_context=GrowthContextInput(decomposicao_g1=(4.0, 1.0, 1.0)),
            num_acoes=1000.0,
        )
        eff = apply_dcf_guardrails(req)
        # teto_g_perp = max(4.5, 4.0 + 1.0) = 5.0
        assert eff.cresc_perp_efetivo == 5.0
        assert any(a.campo == "cresc_perp" for a in eff.report.ajustes)

    def test_telecom_ifrs16_and_oligopoly_cap(self):
        with pytest.raises(ValueError, match="IFRS 16"):
            apply_dcf_guardrails(
                DCFInput(
                    ticker="TIMS3",
                    fclf_inicial=1000.0,
                    taxas_crescimento=[4.0],
                    wacc=12.0,
                    cresc_perp=3.5,
                    num_acoes=100.0,
                )
            )

        with pytest.raises(ValueError, match="oligopólio"):
            apply_dcf_guardrails(
                DCFInput(
                    ticker="VIVT3",
                    fclf_inicial=1000.0,
                    taxas_crescimento=[8.0, 4.0],
                    wacc=12.0,
                    cresc_perp=3.5,
                    num_acoes=100.0,
                    growth_context=GrowthContextInput(market_share_dinamica="estavel"),
                    telecom=TelecomGuardrailInput(ifrs16_expurgado=True, teto_crescimento_oligopolio=5.0),
                )
            )

    def test_dcf_error_validations(self):
        with pytest.raises(ValueError, match="WACC"):
            apply_dcf_guardrails(
                DCFInput(
                    ticker="TEST3",
                    fclf_inicial=100.0,
                    taxas_crescimento=[4.0],
                    wacc=3.0,
                    cresc_perp=3.0,
                    num_acoes=10.0,
                    ntnb=-2.5,
                )
            )
        with pytest.raises(ValueError, match="ações"):
            apply_dcf_guardrails(
                DCFInput(
                    ticker="TEST3",
                    fclf_inicial=100.0,
                    taxas_crescimento=[4.0],
                    wacc=12.0,
                    cresc_perp=3.0,
                    num_acoes=0.0,
                )
            )
        with pytest.raises(ValueError, match="prazo"):
            apply_dcf_guardrails(
                DCFInput(
                    ticker="CCRO3",
                    fclf_inicial=100.0,
                    taxas_crescimento=[4.0],
                    wacc=12.0,
                    cresc_perp=3.0,
                    num_acoes=10.0,
                    concessao=ConcessionConfig(prazo_concessao_anos=0),
                )
            )


class TestFinancialsGuardrails:
    def test_roe_10a_cap_and_fisher_ke_floors(self):
        eff_banco = apply_financials_guardrails(
            FinancialsInput(
                ticker="ITUB4",
                tipo="banco",
                ntnb=5.0,
                vpa=10.0,
                roe=25.0,
                roe_10a=20.0,
                ke=10.0,
                cresc_perp=5.0,
                pdd_atual=50.0,
                pdd_media_5a=100.0,
                num_acoes=100.0,
                margem_seguranca=20.0,
            )
        )
        # Rf_nom = 8.675 -> banco floor = 12.175 -> round = 12.17
        assert round(eff_banco.ke_efetivo, 2) == 12.17
        assert eff_banco.roe_efetivo == 20.0
        assert eff_banco.roe_truncado_por_ciclo is True
        assert eff_banco.cresc_perp_efetivo == 4.5
        # Gradual com roe_truncado_por_ciclo -> margem 25.0
        assert eff_banco.margem_seguranca_efetiva == 25.0

        eff_seg = apply_financials_guardrails(
            FinancialsInput(
                ticker="BBSE3",
                tipo="seguradora",
                ntnb=6.0,
                vpa=10.0,
                roe=30.0,
                ke=10.0,
                cresc_perp=3.5,
                num_acoes=100.0,
            )
        )
        assert round(eff_seg.ke_efetivo, 2) == 11.71

    def test_gradual_vs_strict_penalties_and_validation(self):
        eff_grad = apply_financials_guardrails(
            FinancialsInput(
                ticker="CXSE3",
                tipo="seguradora",
                vpa=4.6,
                roe=32.0,
                ke=13.5,
                cresc_perp=3.5,
                num_acoes=3000.0,
                sinistralidade_atual=80.0,
                sinistralidade_media_5a=70.0,
                prazo_acordo_anos=5.0,
                modo_penalizacao="gradual",
            )
        )
        assert eff_grad.margem_seguranca_efetiva == 35.0

        eff_strict = apply_financials_guardrails(
            FinancialsInput(
                ticker="CXSE3",
                tipo="seguradora",
                vpa=4.6,
                roe=32.0,
                ke=13.5,
                cresc_perp=3.5,
                num_acoes=3000.0,
                prazo_acordo_anos=9.0,
                modo_penalizacao="estrito",
            )
        )
        assert eff_strict.margem_seguranca_efetiva == 40.0

        with pytest.raises(ValueError, match="sinistralidade"):
            apply_financials_guardrails(
                FinancialsInput(
                    ticker="BBSE3",
                    tipo="seguradora",
                    vpa=10.0,
                    roe=20.0,
                    ke=12.0,
                    cresc_perp=4.0,
                    num_acoes=100.0,
                    sinistralidade_atual=-5.0,
                    sinistralidade_media_5a=70.0,
                )
            )
        with pytest.raises(ValueError, match="prazo"):
            apply_financials_guardrails(
                FinancialsInput(
                    ticker="BBSE3",
                    tipo="seguradora",
                    vpa=10.0,
                    roe=20.0,
                    ke=12.0,
                    cresc_perp=4.0,
                    num_acoes=100.0,
                    prazo_acordo_anos=-1.0,
                )
            )

    def test_dynamic_spread_sanity_no_leak(self):
        eff_alert = apply_financials_guardrails(
            FinancialsInput(
                ticker="CXSE3",
                tipo="seguradora",
                vpa=4.60,
                roe=32.8,
                ke=17.1,
                cresc_perp=4.0,
                num_acoes=3000.0,
            )
        )
        assert eff_alert.spread_ke_g_pct == 13.1
        assert eff_alert.limite_spread_nominal_pct == 10.5
        assert len(eff_alert.report.alertas) == 1
        assert "Spread (Ke - g)" in eff_alert.report.alertas[0]
        assert "yield" not in eff_alert.report.alertas[0].lower()

        eff_ok = apply_financials_guardrails(
            FinancialsInput(
                ticker="BBAS3",
                vpa=30.0,
                roe=21.0,
                ke=16.62,
                cresc_perp=4.5,
                ntnb=7.2,
                num_acoes=5700.0,
            )
        )
        assert eff_ok.report.alertas == []


class TestHoldingAndSaudeGuardrails:
    def test_holding_guardrails(self):
        eff = apply_holding_guardrails(
            HoldingInput(
                ticker="ITSA4",
                ntnb=7.0,
                ke_holding=10.0,
                divida_liquida_holding=1000.0,
                num_acoes_holding=10300.0,
                participacoes=[
                    HoldingStakeInput(
                        nome="Itaú",
                        ticker="ITUB4",
                        quantidade_acoes=3500.0,
                        preco_mercado=30.0,
                        preco_justo_intrinseco=40.0,
                    )
                ],
            )
        )
        assert round(eff.ke_holding_efetivo, 2) == 12.75

        with pytest.raises(ValueError, match="participação"):
            apply_holding_guardrails(
                HoldingInput(
                    ticker="ITSA4",
                    participacoes=[],
                    divida_liquida_holding=0.0,
                    num_acoes_holding=100.0,
                )
            )

    def test_saude_guardrails(self):
        eff = apply_saude_guardrails(
            SaudeInput(
                ticker="ODPV3",
                receita_liquida=1000.0,
                sinistralidade_mlr_pct=75.0,
                ganhos_float=20.0,
                despesas_juros_fixa=0.0,
                ntnb=6.0,
                ke=10.0,
                cresc_perp=6.0,
                num_acoes=100.0,
            )
        )
        assert round(eff.ke_efetivo, 2) == 11.71
        assert eff.cresc_perp_efetivo == 4.5
        assert AuditMetadata(ano_base=2026, trimestre_itr=1).ano_base == 2026
