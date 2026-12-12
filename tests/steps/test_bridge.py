"""Testes unitários para quase-dívidas, ponte EV->Equity, BlindValuationRef e SOTP NAV."""

import pytest

from valuation_engine.schemas.common import ScenarioResult
from valuation_engine.schemas.inputs import (
    BlindValuationRef,
    DCFInput,
    HoldingInput,
    HoldingStakeInput,
    QuasiDebtInput,
)
from valuation_engine.schemas.outputs import (
    DCFDetails,
    QuasiDebtResult,
    TerminalValueResult,
    ValuationResult,
)
from valuation_engine.steps.bridge import (
    apply_margin_of_safety,
    bridge_ev_to_equity,
    calculate_quasi_debt,
    calculate_sotp_nav,
    resolve_holding_stakes,
)


class TestQuasiDebtAndEVBridge:
    def test_quasi_debt_contingencies_regulatory_and_orthogonal_outros(self):
        qd = calculate_quasi_debt(
            QuasiDebtInput(
                divida_financeira_liquida=2000.0,
                passivos_contingentes=1000.0,
                outros_passivos=500.0,
                passivos_regulatorios=100.0,
                aliquota_ir_csll=34.0,
            )
        )
        # contingentes: 1000 * 0.66 = 660 (benefício 340); regulatório: 100 * 0.66 = 66 (benefício 34)
        assert qd.passivos_contingentes_bruto == 1000.0
        assert qd.passivos_contingentes_liquidos == 660.0
        assert qd.passivos_regulatorios == 66.0
        assert qd.ativo_regulatorio_mi == 0.0
        assert qd.beneficio_fiscal_quase_divida_mi == 374.0
        assert qd.outros_passivos_nao_dedutiveis == 500.0
        assert qd.outros_passivos_deduzidos == 1226.0
        assert qd.divida_total_ajustada == 3226.0
        assert qd.usa_cenario_ajustado is True

    def test_quasi_debt_negative_regulatory_as_asset(self):
        qd = calculate_quasi_debt(
            QuasiDebtInput(
                divida_financeira_liquida=5000.0,
                passivos_regulatorios=-500.0,
            )
        )
        assert qd.ativo_regulatorio_mi == 500.0
        assert qd.passivos_regulatorios == -500.0
        assert qd.divida_total_ajustada == 4500.0
        assert qd.usa_cenario_ajustado is True

    def test_bridge_ev_to_equity_and_margin_of_safety(self):
        assert apply_margin_of_safety(50.0, 20.0) == pytest.approx(40.0)
        assert apply_margin_of_safety(-10.0, 20.0) == 0.0

        qd = calculate_quasi_debt(QuasiDebtInput(divida_financeira_liquida=2000.0, outros_passivos=1000.0))
        bridge = bridge_ev_to_equity(
            soma_pv_fluxos=2000.0,
            vp_terminal=8500.0,
            provisao_queima_caixa=500.0,
            quasi_debt=qd,
            num_acoes=1000.0,
            margem_seguranca_pct=20.0,
        )
        assert bridge.enterprise_value_bruto == 10500.0
        assert bridge.enterprise_value == 10000.0
        # Base: (10000 - 2000) / 1000 = 8.00 | Ajustado: (10000 - 3000) / 1000 = 7.00
        assert bridge.cenarios[0].preco_justo == 8.0
        assert bridge.cenarios[1].preco_justo == 7.0
        assert bridge.preco_justo_oficial == 7.0
        assert bridge.preco_teto_oficial == 5.6
        assert bridge.divida_oficial == 3000.0


class TestHoldingBridgeAndSOTP:
    def _write_valid_ref_json(self, path, preco_justo: float) -> None:
        req = DCFInput(
            ticker="ITUB4",
            fclf_inicial=1000.0,
            taxas_crescimento=[4.0],
            wacc=12.0,
            cresc_perp=3.5,
            num_acoes=100.0,
        )
        res = ValuationResult(
            ticker="ITUB4",
            modelo="dcf_fcff",
            preco_justo=preco_justo,
            preco_teto=round(preco_justo * 0.8, 2),
            margem_seguranca=20.0,
            taxa_desconto_efetiva=12.0,
            cresc_perp_efetivo=3.5,
            num_acoes=100.0,
            cenarios=[ScenarioResult(nome="cenario_base", descricao="Base", preco_justo=preco_justo, preco_teto=round(preco_justo * 0.8, 2))],
            detalhes=DCFDetails(
                fclf_inicial_efetivo=1000.0,
                soma_pv_fluxos=900.0,
                terminal=TerminalValueResult(fluxo_terminal=1035.0, valor_terminal_bruto=12000.0, vp_terminal=10700.0),
                deficit_capex=0.0,
                provisao_queima_caixa=0.0,
                enterprise_value_bruto=11600.0,
                enterprise_value=11600.0,
                equity_value=11600.0,
                divida=QuasiDebtResult(
                    divida_financeira_liquida=0.0,
                    passivos_contingentes_bruto=0.0,
                    passivos_contingentes_liquidos=0.0,
                    beneficio_fiscal_quase_divida_mi=0.0,
                    passivos_regulatorios=0.0,
                    ativo_regulatorio_mi=0.0,
                    outros_passivos_nao_dedutiveis=0.0,
                    outros_passivos_deduzidos=0.0,
                    divida_total_ajustada=0.0,
                    usa_cenario_ajustado=False,
                ),
            ),
            inputs=req,
        )
        path.write_text(res.model_dump_json(), encoding="utf-8")

    def test_resolve_holding_stakes_blind_ref_and_errors(self, tmp_path):
        ref_path = tmp_path / "ITUB4_valuation.json"
        self._write_valid_ref_json(ref_path, preco_justo=42.50)

        stakes = resolve_holding_stakes(
            [
                HoldingStakeInput(
                    nome="Itaú",
                    ticker="ITUB4",
                    quantidade_acoes=3500.0,
                    preco_mercado=35.0,
                    valuation_ref=BlindValuationRef(valuation_json_path=str(ref_path)),
                    dpa_esperado=2.50,
                )
            ]
        )
        assert len(stakes) == 1
        assert stakes[0].fonte_preco_intrinseco == "valuation_ref"
        assert stakes[0].preco_justo_intrinseco == 42.50
        assert stakes[0].valor_intrinseco_bruto_mi == 3500.0 * 42.50

        # Missing file -> ValueError (never FileNotFoundError)
        with pytest.raises(ValueError, match="valuation_ref"):
            resolve_holding_stakes(
                [
                    HoldingStakeInput(
                        nome="Missing",
                        ticker="MISS3",
                        quantidade_acoes=10.0,
                        preco_mercado=10.0,
                        valuation_ref=BlindValuationRef(valuation_json_path=str(tmp_path / "missing.json")),
                    )
                ]
            )

        # Invalid JSON -> ValueError
        bad_json = tmp_path / "bad.json"
        bad_json.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(ValueError, match="valuation_ref"):
            resolve_holding_stakes(
                [
                    HoldingStakeInput(
                        nome="Bad",
                        ticker="BAD3",
                        quantidade_acoes=10.0,
                        preco_mercado=10.0,
                        valuation_ref=BlindValuationRef(valuation_json_path=str(bad_json)),
                    )
                ]
            )

        # Non-positive preco_justo in ref -> ValueError
        zero_ref = tmp_path / "zero.json"
        self._write_valid_ref_json(zero_ref, preco_justo=0.0)
        with pytest.raises(ValueError, match="SOTP Violado"):
            resolve_holding_stakes(
                [
                    HoldingStakeInput(
                        nome="Zero",
                        ticker="ZERO3",
                        quantidade_acoes=10.0,
                        preco_mercado=10.0,
                        valuation_ref=BlindValuationRef(valuation_json_path=str(zero_ref)),
                    )
                ]
            )

        # Neither intrinsic nor valuation_ref -> anti-bubble ValueError
        with pytest.raises(ValueError, match="SOTP Violado"):
            resolve_holding_stakes(
                [
                    HoldingStakeInput(
                        nome="MarketOnly",
                        ticker="MKT3",
                        quantidade_acoes=10.0,
                        preco_mercado=20.0,
                    )
                ]
            )

    def test_calculate_sotp_nav_harmonization_and_pis_cofins(self):
        req = HoldingInput(
            ticker="ITSA4",
            participacoes=[
                HoldingStakeInput(
                    nome="Itaú",
                    ticker="ITUB4",
                    quantidade_acoes=100.0,
                    preco_mercado=100.0,
                    preco_justo_intrinseco=100.0,
                    dpa_esperado=10.0,
                )
            ],
            divida_liquida_holding=1000.0,
            num_acoes_holding=100.0,
            desconto_holding_pct=20.0,
            despesas_adm_holding=120.0,
            ke_holding=12.0,
            pct_jcp=50.0,
            deduzir_despesas_do_desconto=True,
        )
        stakes = resolve_holding_stakes(req.participacoes)
        nav = calculate_sotp_nav(req, stakes, ke_holding_efetivo=12.0)

        assert nav.vp_despesas_adm_holding_mi == 1411.76
        assert nav.desconto_holding_residual_intrinseco_pct == 4.31
        assert nav.vazamento_pis_cofins_jcp_mi == 46.25
        assert nav.dpa_holding_projetado == 8.3375
        assert len(nav.cenarios) == 2
        assert nav.cenarios[0].nome == "sotp_mercado"
        assert nav.cenarios[1].nome == "sotp_intrinseco"
