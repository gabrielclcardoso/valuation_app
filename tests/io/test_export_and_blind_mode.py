"""Testes de exportação JSON, formatação Markdown CVM/PDF e blindagem estrita do Modo Cego."""

import re
from pathlib import Path

import pytest

from valuation_engine.io import (
    format_blind_dossier,
    format_cvm_markdown,
    format_pdf_slices_markdown,
    format_validation_report,
    load_valuation_json,
    save_valuation_json,
)
from valuation_engine.pipelines import run_valuation, validate_valuation_request
from valuation_engine.steps.bridge import calculate_quasi_debt
from valuation_engine.schemas import (
    AuditMetadata,
    BalanceSheetSnapshot,
    CapitalStructure,
    CvmAccountingDossier,
    DCFHistoricalSummary,
    DCFInput,
    FinancialsInput,
    HoldingInput,
    HoldingStakeInput,
    IndividualHoldingSnapshot,
    PdfDocumentSlices,
    PdfDossier,
    PdfPageSlice,
    PeriodFinancials,
    QuasiDebtInput,
    SaudeInput,
    TelecomGuardrailInput,
)

AUDIT_OK = AuditMetadata(
    ano_base=2025,
    trimestre_itr=4,
    fonte_evidencia="CVM DFP 2025",
    empresa="Companhia Teste",
    setor="Setor Teste",
)


class TestJsonExportAndLoad:
    def test_save_and_load_valuation_json_roundtrip(self, tmp_path: Path):
        req = DCFInput(
            ticker="sapr4",
            fclf_inicial=600.0,
            taxas_crescimento=[6.0, 5.0, 4.0],
            wacc=12.0,
            cresc_perp=3.5,
            divida=QuasiDebtInput(divida_financeira_liquida=2000.0),
            num_acoes=1000.0,
            dpa_projetado=0.50,
            audit=AUDIT_OK,
        )
        res = run_valuation(req, reference_year=2026)
        out_path = save_valuation_json(res, tmp_path / "nested" / "SAPR4_valuation.json")
        assert out_path.exists()

        loaded = load_valuation_json(out_path)
        assert loaded == res


class TestStrictBlindMode:
    def test_blind_dossier_dcf_no_prices_or_ev_or_bazin_ceilings(self):
        req = DCFInput(
            ticker="REG3",
            fclf_inicial=100.0,
            taxas_crescimento=[5.0, 4.0],
            wacc=12.0,
            cresc_perp=3.0,
            divida=QuasiDebtInput(
                divida_financeira_liquida=200.0,
                passivos_contingentes=100.0,
                passivos_regulatorios=-50.0,
            ),
            num_acoes=50.0,
            dpa_projetado=0.60,
            audit=AUDIT_OK,
        )
        res = run_valuation(req, reference_year=2026)
        dossier_txt = format_blind_dossier(res, "valuations/REG3_valuation.json")

        assert "[Preservado no JSON para Modo Cego]" in dossier_txt
        assert "Passivos Contingentes (Bruto): R$ 100.00 Mi" in dossier_txt
        assert "Ativo Regulatório Líquido: R$ 50.00 Mi" in dossier_txt
        assert "Dívida Total Ajustada" in dossier_txt
        assert "DPA projetado de R$ 0.60 (Tetos Bazin 6% e 8% no JSON)" in dossier_txt

        assert res.bazin is not None
        forbidden_values = [
            f"{res.preco_justo:.2f}",
            f"{res.preco_teto:.2f}",
            f"{res.detalhes.enterprise_value:.2f}",  # type: ignore[union-attr]
            f"{res.detalhes.enterprise_value:,.2f}",  # type: ignore[union-attr]
            f"{res.detalhes.equity_value:.2f}",  # type: ignore[union-attr]
            f"{res.detalhes.equity_value:,.2f}",  # type: ignore[union-attr]
            f"{res.bazin.preco_teto_bazin_6pct:.2f}",
            f"{res.bazin.preco_teto_bazin_8pct:.2f}",
            f"{res.bazin.yield_on_cost_no_preco_teto_modelo:.2f}%",
        ]
        for sc in res.cenarios:
            forbidden_values.append(f"{sc.preco_justo:.2f}")
            forbidden_values.append(f"{sc.preco_teto:.2f}")

        for val in forbidden_values:
            assert val not in dossier_txt, f"Vazamento de Modo Cego DCF encontrado: {val}"

    def test_blind_dossier_financials_no_pvp_pl_yield_or_bazin_leak(self):
        req = FinancialsInput(
            ticker="CXSE3",
            tipo="seguradora",
            vpa=4.60,
            roe=32.8,
            ke=17.1,
            cresc_perp=4.0,
            payout=90.0,
            num_acoes=3000.0,
            audit=AUDIT_OK,
        )
        res = run_valuation(req, reference_year=2026)
        dossier_txt = format_blind_dossier(res, "valuations/CXSE3_valuation.json")

        assert "[Preservado no JSON para Modo Cego]" in dossier_txt
        assert "ALERTA METODOLÓGICO" in dossier_txt
        assert res.bazin is not None
        assert f"DPA projetado de R$ {res.bazin.dpa_projetado:.2f}" in dossier_txt

        det = res.detalhes
        forbidden = [
            f"{res.preco_justo:.2f}",
            f"{res.preco_teto:.2f}",
            f"{det.p_vp_justo_gordon:.3f}",  # type: ignore[union-attr]
            f"{det.p_vp_justo_gordon:.2f}x",  # type: ignore[union-attr]
            f"{det.p_l_justo_implicito:.2f}",  # type: ignore[union-attr]
            f"{det.dividend_yield_justo_pct:.2f}%",  # type: ignore[union-attr]
            f"{det.dividend_yield_justo_pct:.1f}%",  # type: ignore[union-attr]
            f"{res.bazin.preco_teto_bazin_6pct:.2f}",
            f"{res.bazin.preco_teto_bazin_8pct:.2f}",
        ]
        for val in forbidden:
            assert val not in dossier_txt, f"Vazamento de Modo Cego Financials encontrado: {val}"

    def test_blind_dossier_sotp_holding_no_nav_or_stake_intrinsic_leak(self):
        req = HoldingInput(
            ticker="ITSA4",
            participacoes=[
                HoldingStakeInput(
                    nome="Itaú Unibanco",
                    ticker="ITUB4",
                    quantidade_acoes=3500.0,
                    preco_mercado=34.0,
                    preco_justo_intrinseco=41.23,
                    dpa_esperado=2.40,
                )
            ],
            divida_liquida_holding=3200.0,
            num_acoes_holding=10300.0,
            audit=AUDIT_OK,
        )
        res = run_valuation(req, reference_year=2026)
        dossier_txt = format_blind_dossier(res, "valuations/ITSA4_valuation.json")

        assert "[Preservado no JSON para Modo Cego]" in dossier_txt
        assert res.bazin is not None
        det = res.detalhes
        forbidden = [
            f"{res.preco_justo:.2f}",
            f"{res.preco_teto:.2f}",
            f"{det.total_mercado_bruto_mi:,.2f}",  # type: ignore[union-attr]
            f"{det.total_intrinseco_bruto_mi:,.2f}",  # type: ignore[union-attr]
            f"{det.nav_mercado_liquido_mi:,.2f}",  # type: ignore[union-attr]
            f"{det.nav_intrinseco_liquido_mi:,.2f}",  # type: ignore[union-attr]
            "41.23",
            f"{det.participacoes[0].valor_intrinseco_bruto_mi:,.2f}",  # type: ignore[union-attr]
            f"{res.bazin.preco_teto_bazin_6pct:.2f}",
            f"{res.bazin.preco_teto_bazin_8pct:.2f}",
        ]
        for val in forbidden:
            assert val not in dossier_txt, f"Vazamento de Modo Cego Holding encontrado: {val}"

    def test_blind_dossier_saude_no_prices_or_bazin_ceilings(self):
        req = SaudeInput(
            ticker="SAUD3",
            receita_liquida=1000.0,
            sinistralidade_mlr_pct=75.0,
            despesas_adm_comerciais_pct=10.0,
            ganhos_float=25.0,
            despesas_juros_fixa=0.0,
            ke=13.0,
            cresc_perp=3.5,
            num_acoes=100.0,
            audit=AUDIT_OK,
        )
        res = run_valuation(req, reference_year=2026)
        dossier_txt = format_blind_dossier(res, "valuations/SAUD3_valuation.json")

        assert res.bazin is not None
        assert f"DPA projetado de R$ {res.bazin.dpa_projetado:.2f}" in dossier_txt
        forbidden = [
            f"{res.preco_justo:.2f}",
            f"{res.preco_teto:.2f}",
            f"{res.bazin.preco_teto_bazin_6pct:.2f}",
            f"{res.bazin.preco_teto_bazin_8pct:.2f}",
        ]
        for val in forbidden:
            assert val not in dossier_txt, f"Vazamento de Modo Cego Saúde encontrado: {val}"

    def test_format_validation_report_is_strictly_blind_across_models(self):
        h_req = HoldingInput(
            ticker="ITSA4",
            participacoes=[
                HoldingStakeInput(
                    nome="Itaú",
                    ticker="ITUB4",
                    quantidade_acoes=3500.0,
                    preco_mercado=34.0,
                    preco_justo_intrinseco=41.23,
                    dpa_esperado=2.40,
                )
            ],
            divida_liquida_holding=3200.0,
            num_acoes_holding=10300.0,
            audit=AUDIT_OK,
        )
        val_report = validate_valuation_request(h_req, reference_year=2026)
        text = format_validation_report(val_report)
        assert "VALIDAÇÃO PRÉ-CÁLCULO (MODO CEGO)" in text
        assert "41.23" not in text
        assert "144,305" not in text
        assert "119,000" not in text
        assert "preco_justo" not in text

    @pytest.mark.parametrize(
        ("ticker", "passivos_cont", "pct_ded", "passivos_reg", "expected_pct_str", "expected_total_shield_mi"),
        [
            ("CPFE3", 1697.35, 80.71, 549.43, "27.4%", 652.58),
            ("TIMS3", 1483.20, 40.68, 5097.00, "13.8%", 1938.12),
        ],
    )
    def test_blind_dossier_tax_shield_pct_excludes_regulatory_while_bridge_unchanged(
        self,
        ticker: str,
        passivos_cont: float,
        pct_ded: float,
        passivos_reg: float,
        expected_pct_str: str,
        expected_total_shield_mi: float,
    ):
        qd_input = QuasiDebtInput(
            divida_financeira_liquida=10_000.0,
            passivos_contingentes=passivos_cont,
            pct_contingencia_dedutivel=pct_ded,
            passivos_regulatorios=passivos_reg,
            aliquota_ir_csll=34.0,
        )
        direct_qd = calculate_quasi_debt(qd_input)
        assert direct_qd.beneficio_fiscal_quase_divida_mi == expected_total_shield_mi

        req = DCFInput(
            ticker=ticker,
            fclf_inicial=2000.0,
            taxas_crescimento=[4.0, 3.5],
            wacc=12.0,
            cresc_perp=3.5,
            divida=qd_input,
            num_acoes=1000.0,
            dpa_projetado=1.0,
            telecom=TelecomGuardrailInput(ifrs16_expurgado=True) if ticker == "TIMS3" else None,
            audit=AUDIT_OK,
        )
        res = run_valuation(req, reference_year=2026)
        assert res.detalhes is not None
        assert res.detalhes.divida.beneficio_fiscal_quase_divida_mi == expected_total_shield_mi  # type: ignore[union-attr]

        dossier_txt = format_blind_dossier(res, f"valuations/{ticker}_valuation.json")
        assert f"Benefício Fiscal Efetivo de {expected_pct_str}" in dossier_txt
        assert "38.4%" not in dossier_txt
        assert "130.7%" not in dossier_txt

        m = re.search(r"Benefício Fiscal Efetivo de (\d+(?:\.\d+)?)%", dossier_txt)
        assert m is not None
        displayed_pct = float(m.group(1))
        assert 0.0 <= displayed_pct <= qd_input.aliquota_ir_csll

        assert res.bazin is not None
        forbidden = [
            f"{res.preco_justo:.2f}",
            f"{res.preco_teto:.2f}",
            f"{res.detalhes.enterprise_value:,.2f}",  # type: ignore[union-attr]
            f"{res.detalhes.equity_value:,.2f}",  # type: ignore[union-attr]
            f"{res.bazin.preco_teto_bazin_6pct:.2f}",
            f"{res.bazin.preco_teto_bazin_8pct:.2f}",
        ]
        for val in forbidden:
            assert val not in dossier_txt, f"Vazamento de Modo Cego encontrado: {val}"


class TestCvmAndPdfMarkdown:
    def test_format_cvm_markdown_uses_json_spec_fields_without_cli_flags(self):
        bp = BalanceSheetSnapshot(
            dt_refer="2025-12-31",
            dt_fim_exerc="2025-12-31",
            escopo="con",
            is_bank_schema=False,
            caixa_e_equivalentes_mi=500.0,
            aplicacoes_financeiras_cp_mi=100.0,
            caixa_total_liquidez_mi=600.0,
            divida_cp_ex_ifrs16_mi=200.0,
            divida_lp_ex_ifrs16_mi=1800.0,
            divida_bruta_ex_ifrs16_mi=2000.0,
            passivo_arrendamento_ifrs16_cp_mi=10.0,
            passivo_arrendamento_ifrs16_lp_mi=40.0,
            passivo_arrendamento_ifrs16_total_mi=50.0,
            divida_bruta_com_ifrs16_mi=2050.0,
            divida_liquida_ex_ifrs16_mi=1400.0,
            divida_liquida_com_ifrs16_mi=1450.0,
            provisoes_contingencias_cpc25_mi=150.0,
            provisoes_fiscais_mi=50.0,
            provisoes_trabalhistas_civeis_mi=100.0,
            pct_contingencia_dedutivel_cvm=66.67,
            passivo_atuarial_previdencia_mi=30.0,
            passivo_regulatorio_bruto_mi=0.0,
            ativo_regulatorio_bruto_mi=0.0,
            passivo_regulatorio_liquido_mi=0.0,
            patrimonio_liquido_consolidado_mi=5000.0,
            participacao_nao_controladores_mi=0.0,
            patrimonio_liquido_controlador_mi=5000.0,
            vpa_controlador_rs=5.0,
        )
        pf = PeriodFinancials(
            periodo="2025",
            escopo="con",
            receita_liquida_mi=4000.0,
            resultado_bruto_mi=2000.0,
            ebit_mi=1200.0,
            depreciacao_amortizacao_mi=300.0,
            ebitda_contabil_aprox_mi=1500.0,
            equivalencia_patrimonial_mi=0.0,
            resultado_financeiro_mi=-150.0,
            despesas_financeiras_dre_mi=-200.0,
            ebt_mi=1050.0,
            ir_csll_mi=-350.0,
            lucro_liquido_consolidado_mi=700.0,
            lucro_liquido_controlador_mi=700.0,
            roe_contabil_pct=14.0,
            fco_reportado_mi=1100.0,
            fci_reportado_mi=-400.0,
            fcf_financiamento_mi=-300.0,
            juros_pagos_no_fco=True,
            juros_pagos_fco_mi=120.0,
            juros_pagos_financiamento_mi=0.0,
            juros_arrendamento_pagos_mi=5.0,
            principal_arrendamento_pago_mi=15.0,
            desembolso_total_arrendamento_mi=20.0,
            capex_imobilizado_intangivel_mi=400.0,
            dividendos_jcp_pagos_mi=250.0,
            dividendos_jcp_recebidos_mi=0.0,
            fcff_contabil_com_ifrs16_mi=779.2,
            fcff_contabil_ex_ifrs16_mi=759.2,
        )
        dossier = CvmAccountingDossier(
            ticker="SAPR4",
            cd_cvm="018627",
            cnpj_cia="76.484.013/0001-45",
            denom_cia="CIA SANEAMENTO DO PARANA - SANEPAR",
            ano_base_dfp=2025,
            ano_itr=2026,
            trimestre_itr=1,
            capital_social=CapitalStructure(
                dt_refer="2026-03-31",
                versao=1,
                escala_acoes_detectada="UNIDADE",
                acoes_on_total_mi=500.0,
                acoes_pn_total_mi=1000.0,
                acoes_total_emitidas_mi=1500.0,
                acoes_tesouraria_mi=0.0,
                acoes_on_ex_tesouraria_mi=500.0,
                acoes_pn_ex_tesouraria_mi=1000.0,
                acoes_ex_tesouraria_mi=1500.0,
            ),
            balanco_itr_recente=bp,
            balanco_dfp_anual=bp,
            controladora_individual=IndividualHoldingSnapshot(
                dt_refer="2025-12-31",
                caixa_total_liquidez_mi=100.0,
                divida_bruta_ex_ifrs16_mi=500.0,
                divida_liquida_ex_ifrs16_mi=400.0,
                despesas_gerais_adm_anual_dfp_mi=50.0,
                dividendos_jcp_recebidos_anual_dfp_mi=300.0,
            ),
            historico_anual={"2025": pf},
            resumo_series_dcf=DCFHistoricalSummary(
                anos=[2024, 2025],
                historico_fcff_com_ifrs16_mi=[700.0, 779.2],
                cagr_fcff_com_ifrs16_pct=11.31,
                historico_fcff_ex_ifrs16_mi=[680.0, 759.2],
                cagr_fcff_ex_ifrs16_pct=11.65,
            ),
        )

        md = format_cvm_markdown(dossier)
        assert "num_acoes" in md
        assert "divida.divida_financeira_liquida" in md
        assert "telecom.ifrs16_expurgado" in md
        assert "growth_context.historico_fcf" in md
        assert "divida_liquida_holding" in md
        assert "despesas_adm_holding" in md
        assert "--num-acoes" not in md
        assert "--divida-liq" not in md
        assert "--historico-fcf" not in md
        assert "--ifrs16-expurgado" not in md
        assert "Passivo Atuarial / Previdenciário (Bruto CVM" in md
        assert "não aplica escudo fiscal automático" in md
        assert "(`divida.outros_passivos` líquido de IR)" not in md
        assert "### Alertas de Qualidade de Dados" not in md
        assert len(md) < 7000

    def _make_sample_bp(
        self,
        *,
        dt_refer: str = "2026-09-30",
        is_bank_schema: bool = False,
        provisoes: float = 0.0,
        passivo_reg: float = 0.0,
        pl_ctrl: float = 10000.0,
        vpa: float = 10.0,
    ) -> BalanceSheetSnapshot:
        return BalanceSheetSnapshot(
            dt_refer=dt_refer,
            dt_fim_exerc=dt_refer,
            escopo="con",
            is_bank_schema=is_bank_schema,
            caixa_e_equivalentes_mi=1200.0,
            aplicacoes_financeiras_cp_mi=300.0,
            caixa_total_liquidez_mi=1500.0,
            divida_cp_ex_ifrs16_mi=200.0,
            divida_lp_ex_ifrs16_mi=800.0,
            divida_bruta_ex_ifrs16_mi=1000.0,
            passivo_arrendamento_ifrs16_cp_mi=20.0,
            passivo_arrendamento_ifrs16_lp_mi=80.0,
            passivo_arrendamento_ifrs16_total_mi=100.0,
            divida_bruta_com_ifrs16_mi=1100.0,
            divida_liquida_ex_ifrs16_mi=-500.0,
            divida_liquida_com_ifrs16_mi=-400.0,
            provisoes_contingencias_cpc25_mi=provisoes,
            provisoes_fiscais_mi=provisoes * 0.4,
            provisoes_trabalhistas_civeis_mi=provisoes * 0.6,
            pct_contingencia_dedutivel_cvm=60.0 if provisoes > 0 else None,
            passivo_atuarial_previdencia_mi=0.0,
            passivo_regulatorio_bruto_mi=passivo_reg,
            ativo_regulatorio_bruto_mi=0.0,
            passivo_regulatorio_liquido_mi=passivo_reg,
            patrimonio_liquido_consolidado_mi=pl_ctrl + 200.0,
            participacao_nao_controladores_mi=200.0,
            patrimonio_liquido_controlador_mi=pl_ctrl,
            vpa_controlador_rs=vpa,
        )

    def _make_sample_pf(
        self,
        *,
        periodo: str = "2025",
        receita: float = 5000.0,
        ebit: float = 1500.0,
        da: float = 200.0,
        mep: float = 300.0,
        ll: float = 1100.0,
        roe: float | None = 18.5,
        div_pagos: float = 600.0,
        div_recebidos: float = 120.0,
        capex: float = 250.0,
    ) -> PeriodFinancials:
        return PeriodFinancials(
            periodo=periodo,
            escopo="con",
            receita_liquida_mi=receita,
            resultado_bruto_mi=receita * 0.4,
            ebit_mi=ebit,
            depreciacao_amortizacao_mi=da,
            ebitda_contabil_aprox_mi=ebit + da,
            equivalencia_patrimonial_mi=mep,
            resultado_financeiro_mi=-50.0,
            despesas_financeiras_dre_mi=-100.0,
            ebt_mi=ebit - 50.0,
            ir_csll_mi=-350.0,
            lucro_liquido_consolidado_mi=ll,
            lucro_liquido_controlador_mi=ll,
            roe_contabil_pct=roe,
            fco_reportado_mi=1200.0,
            fci_reportado_mi=-250.0,
            fcf_financiamento_mi=-600.0,
            juros_pagos_no_fco=True,
            juros_pagos_fco_mi=80.0,
            juros_pagos_financiamento_mi=0.0,
            juros_arrendamento_pagos_mi=10.0,
            principal_arrendamento_pago_mi=20.0,
            desembolso_total_arrendamento_mi=30.0,
            capex_imobilizado_intangivel_mi=capex,
            dividendos_jcp_pagos_mi=div_pagos,
            dividendos_jcp_recebidos_mi=div_recebidos,
            fcff_contabil_com_ifrs16_mi=950.0,
            fcff_contabil_ex_ifrs16_mi=920.0,
        )

    def _make_sample_dossier(
        self,
        *,
        ticker: str,
        bp_itr: BalanceSheetSnapshot | None,
        bp_dfp: BalanceSheetSnapshot | None,
        pf_by_year: dict[str, PeriodFinancials],
        ctrl_ind: IndividualHoldingSnapshot | None = None,
        acoes_mi: float = 1000.0,
    ) -> CvmAccountingDossier:
        cap = (
            CapitalStructure(
                dt_refer="2026-09-30",
                versao=1,
                escala_acoes_detectada="UNIDADE",
                acoes_on_total_mi=acoes_mi,
                acoes_pn_total_mi=0.0,
                acoes_total_emitidas_mi=acoes_mi,
                acoes_tesouraria_mi=0.0,
                acoes_on_ex_tesouraria_mi=acoes_mi,
                acoes_pn_ex_tesouraria_mi=0.0,
                acoes_ex_tesouraria_mi=acoes_mi,
            )
            if acoes_mi > 0
            else None
        )
        return CvmAccountingDossier(
            ticker=ticker,
            cd_cvm="019348",
            cnpj_cia="00.000.000/0001-00",
            denom_cia=f"COMPANHIA {ticker}",
            ano_base_dfp=2025,
            ano_itr=2026,
            trimestre_itr=3,
            capital_social=cap,
            balanco_itr_recente=bp_itr,
            balanco_dfp_anual=bp_dfp,
            controladora_individual=ctrl_ind,
            historico_anual=pf_by_year,
            resumo_series_dcf=DCFHistoricalSummary(
                anos=[2024, 2025],
                historico_fcff_com_ifrs16_mi=[900.0, 950.0],
                cagr_fcff_com_ifrs16_pct=5.56,
                historico_fcff_ex_ifrs16_mi=[880.0, 920.0],
                cagr_fcff_ex_ifrs16_pct=4.55,
            ),
        )

    def test_format_cvm_markdown_gordon_ddm_omits_dcf_and_leases(self):
        bp_itr = self._make_sample_bp(dt_refer="2026-09-30", is_bank_schema=True, provisoes=150.0, pl_ctrl=12000.0, vpa=12.0)
        bp_dfp = self._make_sample_bp(dt_refer="2025-12-31", is_bank_schema=True, provisoes=120.0, pl_ctrl=10500.0, vpa=10.5)
        pf_2025 = self._make_sample_pf(periodo="2025")
        dossier = self._make_sample_dossier(ticker="ITUB4", bp_itr=bp_itr, bp_dfp=bp_dfp, pf_by_year={"2025": pf_2025})

        md = format_cvm_markdown(dossier)
        assert "Data-Base Mais Recente" in md
        assert "Caixa e Liquidez Imediata" in md
        assert "Provisões CPC 25" in md
        assert "Patrimônio Líquido Controlador" in md
        assert "VPA Controlador (`vpa`)" in md
        assert "Ref. DFP 2025-12-31" in md
        assert "Dív. Líq. Ex-IFRS16" not in md

        for forbidden in [
            "DÍVIDA LÍQUIDA EX-IFRS 16",
            "DÍVIDA LÍQUIDA COM IFRS 16",
            "Dívida Bruta Financeira",
            "Passivo de Arrendamento (IFRS 16)",
            "FCFF Contábil",
            "CapEx Caixa",
            "VETORES HISTÓRICOS PRONTOS PARA O JSON SPEC",
        ]:
            assert forbidden not in md

        for required_row in [
            "Receita Líquida (`3.01`)",
            "Equivalência Patrimonial",
            "EBIT (`3.05`)",
            "Resultado Financeiro Líquido",
            "Lucro Líquido Controlador",
            "ROE Contábil",
            "Dividendos e JCP Pagos",
            "Dividendos e JCP Recebidos",
        ]:
            assert required_row in md

        assert "### Alertas de Qualidade de Dados" not in md
        assert len(md) < 7000

        # Quando Provisões CPC 25 == 0, linha deve ser omitida
        bp_no_prov = self._make_sample_bp(dt_refer="2026-09-30", is_bank_schema=True, provisoes=0.0, pl_ctrl=12000.0, vpa=12.0)
        md_no_prov = format_cvm_markdown(
            self._make_sample_dossier(ticker="ITUB4", bp_itr=bp_no_prov, bp_dfp=bp_dfp, pf_by_year={"2025": pf_2025})
        )
        assert "Provisões CPC 25" not in md_no_prov

    def test_format_cvm_markdown_sotp_holding_elevates_individual_and_omits_fcff(self):
        bp_itr = self._make_sample_bp(dt_refer="2026-09-30", pl_ctrl=90000.0, vpa=9.0)
        bp_dfp = self._make_sample_bp(dt_refer="2025-12-31", pl_ctrl=85000.0, vpa=8.5)
        pf_2025 = self._make_sample_pf(periodo="2025", mep=15000.0)
        ctrl = IndividualHoldingSnapshot(
            dt_refer="2026-09-30",
            caixa_total_liquidez_mi=2178.0,
            divida_bruta_ex_ifrs16_mi=3079.0,
            divida_liquida_ex_ifrs16_mi=901.0,
            despesas_gerais_adm_anual_dfp_mi=185.0,
            dividendos_jcp_recebidos_anual_dfp_mi=18655.0,
        )
        dossier = self._make_sample_dossier(
            ticker="ITSA4",
            bp_itr=bp_itr,
            bp_dfp=bp_dfp,
            pf_by_year={"2025": pf_2025},
            ctrl_ind=ctrl,
        )

        md = format_cvm_markdown(dossier)
        assert "Visão Controladora Individual (Para SOTP Holdings)" in md
        assert "divida_liquida_holding" in md
        assert "despesas_adm_holding" in md
        assert "dividendos_jcp_recebidos_anual_dfp_mi" in md
        assert md.index("Visão Controladora Individual (Para SOTP Holdings)") < md.index("Patrimônio Líquido Controlador")
        assert md.index("Patrimônio Líquido Controlador") < md.index("VPA Controlador (`vpa`)")

        assert "Equivalência Patrimonial" in md
        assert "Lucro Líquido Controlador" in md
        assert "FCFF Contábil" not in md
        assert "DÍVIDA LÍQUIDA EX-IFRS 16" not in md
        assert "VETORES HISTÓRICOS PRONTOS PARA O JSON SPEC" not in md
        assert "### Alertas de Qualidade de Dados" not in md
        assert len(md) < 7000

    def test_format_cvm_markdown_saude_ans_omits_ifrs16_and_fcff_vectors(self):
        bp_itr = self._make_sample_bp(dt_refer="2026-09-30", provisoes=40.0, passivo_reg=250.0, pl_ctrl=3000.0, vpa=3.0)
        bp_dfp = self._make_sample_bp(dt_refer="2025-12-31", provisoes=35.0, passivo_reg=220.0, pl_ctrl=2700.0, vpa=2.7)
        pf_2025 = self._make_sample_pf(periodo="2025", receita=8000.0, ll=450.0)
        dossier = self._make_sample_dossier(ticker="SAUD3", bp_itr=bp_itr, bp_dfp=bp_dfp, pf_by_year={"2025": pf_2025})

        md = format_cvm_markdown(dossier)
        assert "Caixa e Liquidez Imediata" in md
        assert "Provisões CPC 25" in md
        assert "Passivo Regulatório / Setorial Líquido" in md
        assert "Patrimônio Líquido Controlador" in md
        assert "VPA Controlador (`vpa`)" in md
        assert "Resultado Bruto (`3.03`)" in md
        assert "Dividendos e JCP Pagos" in md
        assert "Passivo de Arrendamento (IFRS 16)" not in md
        assert "FCFF Contábil" not in md
        assert "VETORES HISTÓRICOS PRONTOS PARA O JSON SPEC" not in md
        assert "### Alertas de Qualidade de Dados" not in md
        assert len(md) < 7000

    def test_format_cvm_markdown_data_quality_alerts_triggered_on_anomalies(self):
        # 1) DCF com D&A negativo, salto >100% de PL e receita zerada
        bp_itr = self._make_sample_bp(dt_refer="2026-09-30", pl_ctrl=25000.0, vpa=25.0)
        bp_dfp = self._make_sample_bp(dt_refer="2025-12-31", pl_ctrl=10000.0, vpa=10.0)
        pf_2024 = self._make_sample_pf(periodo="2024", da=-120.0, ll=1000.0, roe=10.0)
        pf_2025 = self._make_sample_pf(periodo="2025", receita=0.0, da=300.0, ll=2500.0, roe=10.0, capex=0.0)
        dcf_anomaly = self._make_sample_dossier(
            ticker="CPFE3",
            bp_itr=bp_itr,
            bp_dfp=bp_dfp,
            pf_by_year={"2024": pf_2024, "2025": pf_2025},
        )
        md_dcf = format_cvm_markdown(dcf_anomaly)
        assert "### Alertas de Qualidade de Dados" in md_dcf
        assert "Depreciação & Amortização negativa" in md_dcf
        assert "Variação estrutural relevante de PL Controlador" in md_dcf
        assert "Receita Líquida zerada" in md_dcf
        assert "CapEx Caixa zerado" in md_dcf
        assert len(md_dcf) < 7000

        # 2) Gordon/DDM com receita/MEP zerados, dividendos zerados e ROE None
        pf_bank_bad = self._make_sample_pf(
            periodo="2025", receita=0.0, mep=0.0, ll=500.0, roe=None, div_pagos=0.0
        )
        ddm_anomaly = self._make_sample_dossier(
            ticker="BBSE3",
            bp_itr=bp_dfp,
            bp_dfp=bp_dfp,
            pf_by_year={"2025": pf_bank_bad},
        )
        md_ddm = format_cvm_markdown(ddm_anomaly)
        assert "### Alertas de Qualidade de Dados" in md_ddm
        assert "ROE Contábil indisponível (`None`)" in md_ddm
        assert "Receita Líquida e Equivalência Patrimonial zeradas" in md_ddm
        assert "Dividendos e JCP Pagos zerados" in md_ddm
        assert len(md_ddm) < 7000

        # 3) SOTP Holding sem controladora individual, sem capital social e MEP zerada
        pf_hold_bad = self._make_sample_pf(periodo="2025", mep=0.0, ll=200.0, roe=5.0)
        hold_anomaly = self._make_sample_dossier(
            ticker="ITSA4",
            bp_itr=bp_dfp,
            bp_dfp=bp_dfp,
            pf_by_year={"2025": pf_hold_bad},
            ctrl_ind=None,
            acoes_mi=0.0,
        )
        md_hold = format_cvm_markdown(hold_anomaly)
        assert "### Alertas de Qualidade de Dados" in md_hold
        assert "Capital Social ausente ou total de ações ex-tesouraria <= 0" in md_hold
        assert "Visão Controladora Individual ausente" in md_hold
        assert "Equivalência Patrimonial zerada" in md_hold
        assert len(md_hold) < 7000

    def test_format_pdf_slices_markdown_empty_and_populated(self):
        empty = PdfDossier(ticker="SAPR4", reports_dir="reports", matched_pdfs_count=0, documents=[])
        md_empty = format_pdf_slices_markdown(empty)
        assert "Nenhum PDF correspondente" in md_empty

        pop = PdfDossier(
            ticker="TIMS3",
            reports_dir="reports",
            matched_pdfs_count=1,
            documents=[
                PdfDocumentSlices(
                    filename="TIMS3_Release_2T26.pdf",
                    doc_kind="RELEASE",
                    size_kb=512.0,
                    total_pages=20,
                    sliced_pages_count=1,
                    slices=[
                        PdfPageSlice(
                            pagina=4,
                            score=10,
                            topicos=["EBITDA-AL", "CapEx"],
                            trecho="EBITDA-AL R$ 2.802 Mi",
                        )
                    ],
                )
            ],
        )
        md_pop = format_pdf_slices_markdown(pop)
        assert "TIMS3_Release_2T26.pdf" in md_pop
        assert "[Página 4] EBITDA-AL | CapEx" in md_pop
        assert "EBITDA-AL R$ 2.802 Mi" in md_pop
