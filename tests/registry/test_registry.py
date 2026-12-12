"""Testes unitários para o Registro Unificado de Empresas, Perfis Setoriais e Schemas Pydantic v2."""

import pytest
from pydantic import TypeAdapter, ValidationError

from valuation_engine.registry import (
    COMPANY_REGISTRY,
    PDF_ALIAS_STOP_WORDS,
    SECTOR_RISK_PROFILES,
    CompanyProfile,
    SectorRiskProfile,
    get_pdf_aliases,
    get_sector_risk_profile,
    lookup_company,
    normalize_ticker_prefix,
)
from valuation_engine.schemas import (
    AccountLine,
    AuditMetadata,
    BalanceSheetSnapshot,
    BazinInput,
    BazinResult,
    BlindValuationRef,
    CapitalStructure,
    ConcessionConfig,
    CvmAccountingDossier,
    DCFDetails,
    DCFHistoricalSummary,
    DCFInput,
    FCFFComponents,
    FinancialsDetails,
    FinancialsInput,
    G1Decomposition,
    GrowthContextInput,
    GrowthValidationResult,
    GuardrailAdjustment,
    GuardrailReport,
    HoldingDetails,
    HoldingInput,
    HoldingStakeInput,
    IndividualHoldingSnapshot,
    PdfDocumentSlices,
    PdfDossier,
    PdfPageSlice,
    PeriodFinancials,
    PreparedDossier,
    ProjectionYear,
    QuasiDebtInput,
    QuasiDebtResult,
    ResolvedStakeResult,
    SaudeDetails,
    SaudeInput,
    ScenarioResult,
    TelecomGuardrailInput,
    TerminalValueResult,
    ValidationOnlyResult,
    ValuationDetails,
    ValuationRequest,
    ValuationResult,
    WACCInput,
    WACCResult,
)


class TestCompanyRegistryCompleteness:
    def test_registry_coverage_and_representative_cvm_codes_and_models(self):
        assert len(COMPANY_REGISTRY) == 95
        for prefix, profile in COMPANY_REGISTRY.items():
            assert profile.prefix == prefix
            assert profile.denom_cia
            if profile.cd_cvm is not None:
                assert len(profile.cd_cvm) == 6 and profile.cd_cvm.isdigit()
            if profile.sector_key is not None:
                assert profile.sector_key in SECTOR_RISK_PROFILES

        expected_companies = {
            "PETR4": ("009512", "dcf_fcff", None),
            "ITUB4": ("019348", "gordon_ddm", "banco_privado"),
            "BBAS3": ("001023", "gordon_ddm", "banco_estatal"),
            "BBSE3": ("023159", "gordon_ddm", "seguradora_estatal"),
            "CXSE3": ("023795", "gordon_ddm", "seguradora_estatal"),
            "PSSA3": ("016659", "gordon_ddm", "seguradora_privada"),
            "ITSA4": ("007617", "sotp_holding", None),
            "BRAP4": ("018724", "sotp_holding", None),
            "SAPR4": ("018627", "dcf_fcff", "concessao_estatal"),
            "SBSP3": ("014443", "dcf_fcff", "concessao_privada"),
            "TAEE11": ("020257", "dcf_fcff", "concessao_privada"),
            "NEOE3": ("015539", "dcf_fcff", "concessao_privada"),
            "B3SA3": ("021610", "dcf_fcff", None),
            "WEGE3": ("005410", "dcf_fcff", "industria_varejo"),
            "RENT3": ("019739", "dcf_fcff", "industria_varejo"),
            "RAIL3": ("017450", "dcf_fcff", "concessao_privada"),
            "PRIO3": ("022187", "dcf_fcff", None),
            "ISAE4": ("018716", "dcf_fcff", "concessao_privada"),
            "TRPL4": ("018716", "dcf_fcff", "concessao_privada"),
            "TIMS3": ("024929", "dcf_fcff", "telecom_privada"),
            "VIVT3": ("017671", "dcf_fcff", "telecom_privada"),
            "ODPV3": ("020125", "saude_ans", None),
            "SAUD3": (None, "saude_ans", None),
            "TUPY3": (None, "dcf_fcff", "industria_varejo"),
            "INTB3": (None, "dcf_fcff", "industria_varejo"),
            "SLCE3": (None, "dcf_fcff", None),
            "HAPV3": ("024392", "dcf_fcff", None),
            "OIBR3": (None, "dcf_fcff", "telecom_privada"),
        }
        for ticker, (cd_cvm, default_model, sector_key) in expected_companies.items():
            prof = lookup_company(ticker)
            assert prof is not None, f"Ticker ausente no registry: {ticker}"
            assert prof.cd_cvm == cd_cvm
            assert prof.default_model == default_model
            assert prof.sector_key == sector_key

    def test_expected_pdf_aliases_for_key_companies(self):
        expected_aliases = {
            "BBAS3": ["bbas", "banco do brasil", "bbas3"],
            "BBSE3": ["bbse", "bb seguridade", "bbse3"],
            "CXSE3": ["cxse", "caixa seguridade", "cxse3"],
            "ITUB4": ["itub", "itau unibanco", "itaú unibanco", "itau ", "itaú ", "itub4"],
            "ITSA4": ["itsa", "itausa", "itaúsa", "itsa4"],
            "PETR4": ["petr", "petrobras", "petr4"],
            "PRIO3": ["prio", "prio3"],
            "RENT3": ["rent", "localiza", "rent3"],
            "RAIL3": ["rail", "rumo", "rail3"],
            "B3SA3": ["b3sa", "b3", "b3sa3"],
            "ISAE4": ["isae", "trpl", "isa energia", "cteep", "isae4"],
            "TRPL4": ["isae", "trpl", "isa energia", "cteep", "trpl4"],
            "VIVT3": ["vivt", "telefonica", "telefônica", "vivo", "vivt3"],
            "TIMS3": ["tims", "tim ", "tim-", "tim.", "tims3"],
        }
        for ticker, expected in expected_aliases.items():
            assert get_pdf_aliases(ticker) == expected

    def test_oibr_and_hapv_rules(self):
        oibr = lookup_company("OIBR3")
        assert oibr is not None
        assert oibr.default_model == "dcf_fcff"
        assert oibr.sector_key == "telecom_privada"

        hapv = lookup_company("HAPV3")
        assert hapv is not None
        assert hapv.default_model == "dcf_fcff"

        saud = lookup_company("SAUD3")
        assert saud is not None
        assert saud.default_model == "saude_ans"


class TestLookupAndPdfAliases:
    def test_normalize_ticker_prefix(self):
        assert normalize_ticker_prefix(" sapr4 ") == "SAPR"
        assert normalize_ticker_prefix("TAEE11") == "TAEE"
        assert normalize_ticker_prefix("bbas3") == "BBAS"
        assert normalize_ticker_prefix("VALE") == "VALE"
        assert normalize_ticker_prefix("   ") == ""

    def test_lookup_company(self):
        prof = lookup_company("  sapr11 ")
        assert isinstance(prof, CompanyProfile)
        assert prof.prefix == "SAPR"
        assert prof.cd_cvm == "018627"
        assert prof.default_model == "dcf_fcff"
        assert prof.sector_key == "concessao_estatal"

        assert lookup_company("XXXX3") is None
        assert lookup_company("") is None

    def test_get_pdf_aliases_known_and_dedup(self):
        aliases_sapr = get_pdf_aliases(" sapr4 ", "CIA SANEAMENTO DO PARANA - SANEPAR")
        # 'cia' and 'saneamento' are stop words; 'do' < 4 chars; 'sanepar' already present
        assert aliases_sapr == ["sapr", "sanepar", "sapr4", "parana"]
        assert len(aliases_sapr) == len(set(aliases_sapr))

    def test_get_pdf_aliases_trpl_and_isae(self):
        aliases_trpl = get_pdf_aliases("TRPL4")
        assert aliases_trpl == ["isae", "trpl", "isa energia", "cteep", "trpl4"]

    def test_get_pdf_aliases_unknown_ticker_without_digits_dedup(self):
        aliases_no_digits = get_pdf_aliases("XYZ", "Empresa Holding Brasil S.A. Modelo-Teste")
        # 'empresa' (7), 'holding' (stop), 'brasil' (stop), 's.a.' (stop), 'modelo' (6), 'teste' (5)
        assert aliases_no_digits == ["xyz", "empresa", "modelo", "teste"]

    def test_get_pdf_aliases_unknown_ticker_with_digits(self):
        aliases = get_pdf_aliases("NOVO3", "Companhia Brasileira de Serviços Logística Seguros S/A")
        assert aliases == ["novo", "novo3", "logística"]

    def test_pdf_alias_stop_words_prevent_financial_sector_collisions(self):
        for sw in ("seguridade", "banco", "seguros", "previdencia", "previdência", "caixa"):
            assert sw in PDF_ALIAS_STOP_WORDS

        bbas_aliases = get_pdf_aliases("BBAS3", "BCO BRASIL S.A.")
        bbse_aliases = get_pdf_aliases("BBSE3", "BB SEGURIDADE PARTICIPAÇÕES S.A.")
        cxse_aliases = get_pdf_aliases("CXSE3", "CAIXA SEGURIDADE PARTICIPAÇÕES S.A.")

        assert bbas_aliases == ["bbas", "banco do brasil", "bbas3"]
        assert "bb " not in bbas_aliases
        assert bbse_aliases == ["bbse", "bb seguridade", "bbse3"]
        assert cxse_aliases == ["cxse", "caixa seguridade", "cxse3"]
        assert "seguridade" not in bbse_aliases
        assert "seguridade" not in cxse_aliases
        assert "caixa" not in cxse_aliases


class TestSectorRiskProfiles:
    def test_all_eight_profiles_present(self):
        expected = {
            "seguradora_privada": (0.40, 0.0),
            "seguradora_estatal": (0.40, 1.0),
            "concessao_privada": (0.50, 0.0),
            "concessao_estatal": (0.50, 1.0),
            "telecom_privada": (0.65, 0.0),
            "banco_privado": (0.75, 0.0),
            "banco_estatal": (0.75, 1.0),
            "industria_varejo": (1.00, 0.0),
        }
        assert set(SECTOR_RISK_PROFILES.keys()) == set(expected.keys())
        for key, (beta, spread) in expected.items():
            profile = get_sector_risk_profile(f" {key.upper()} ")
            assert isinstance(profile, SectorRiskProfile)
            assert profile.sector_key == key
            assert profile.beta == beta
            assert profile.state_spread_pct == spread

    def test_unknown_sector_key_raises(self):
        with pytest.raises(ValueError, match="desconhecido"):
            get_sector_risk_profile("cripto_especulativo")


class TestPydanticSchemas:
    def test_ingestion_field_counts(self):
        assert len(BalanceSheetSnapshot.model_fields) == 29
        assert len(PeriodFinancials.model_fields) == 30

    def test_balance_sheet_and_period_financials_validation(self):
        bp = BalanceSheetSnapshot(
            dt_refer="2025-09-30",
            dt_fim_exerc="2025-09-30",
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
            detalhes_passivo=[AccountLine(conta="2.01.04", descricao="Empréstimos", valor_mi=200.0)],
        )
        assert bp.vpa_controlador_rs == 5.0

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
        assert pf.detalhes_dfc == []

        dossier = PreparedDossier(
            ticker="SAPR4",
            cvm=CvmAccountingDossier(
                ticker="SAPR4",
                cd_cvm="018627",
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
                historico_anual={"2025": pf},
                resumo_series_dcf=DCFHistoricalSummary(
                    anos=[2025],
                    historico_fcff_com_ifrs16_mi=[779.2],
                    cagr_fcff_com_ifrs16_pct=None,
                    historico_fcff_ex_ifrs16_mi=[759.2],
                    cagr_fcff_ex_ifrs16_pct=None,
                ),
            ),
            pdfs_locais=PdfDossier(
                ticker="SAPR4",
                reports_dir="reports",
                matched_pdfs_count=1,
                documents=[
                    PdfDocumentSlices(
                        filename="sapr4_release.pdf",
                        doc_kind="RELEASE",
                        size_kb=1024.0,
                        total_pages=30,
                        sliced_pages_count=1,
                        slices=[PdfPageSlice(pagina=5, score=12, topicos=["CapEx"], trecho="CapEx 2026")],
                    )
                ],
            ),
        )
        raw = dossier.model_dump_json()
        restored = PreparedDossier.model_validate_json(raw)
        assert restored.cvm.cd_cvm == "018627"

    def test_ticker_normalization_across_all_request_models(self):
        dcf = DCFInput(
            ticker=" sapr4 ",
            fclf_inicial=500.0,
            taxas_crescimento=[5.0, 4.0],
            wacc=11.5,
            cresc_perp=3.5,
            num_acoes=1000.0,
        )
        assert dcf.ticker == "SAPR4"

        fin = FinancialsInput(
            ticker=" itub4\n",
            vpa=20.0,
            roe=20.0,
            ke=13.5,
            cresc_perp=4.0,
            num_acoes=9000.0,
        )
        assert fin.ticker == "ITUB4"

        hld = HoldingInput(
            ticker=" itsa4 ",
            participacoes=[
                HoldingStakeInput(
                    nome="Itaú",
                    ticker=" itub4 ",
                    quantidade_acoes=3500.0,
                    preco_mercado=30.0,
                    valuation_ref=BlindValuationRef(valuation_json_path="valuations/ITUB4_valuation.json"),
                )
            ],
            divida_liquida_holding=1000.0,
            num_acoes_holding=10000.0,
        )
        assert hld.ticker == "ITSA4"
        assert hld.participacoes[0].ticker == "ITUB4"

        sau = SaudeInput(
            ticker=" odpv3 ",
            receita_liquida=2000.0,
            sinistralidade_mlr_pct=40.0,
            ganhos_float=50.0,
            despesas_juros_fixa=5.0,
            ke=12.5,
            cresc_perp=3.5,
            num_acoes=550.0,
        )
        assert sau.ticker == "ODPV3"

    def test_valuation_request_discriminator(self):
        adapter = TypeAdapter(ValuationRequest)

        req_dcf = adapter.validate_python(
            {
                "modelo": "dcf_fcff",
                "ticker": "wege3",
                "fclf_inicial": 5000.0,
                "taxas_crescimento": [10.0, 8.0],
                "wacc": 12.0,
                "cresc_perp": 4.0,
                "num_acoes": 4190.0,
            }
        )
        assert isinstance(req_dcf, DCFInput)
        assert req_dcf.ticker == "WEGE3"

        req_fin = adapter.validate_python(
            {
                "modelo": "gordon_ddm",
                "ticker": "bbas3",
                "vpa": 30.0,
                "roe": 18.0,
                "ke": 14.0,
                "cresc_perp": 3.5,
                "num_acoes": 5700.0,
            }
        )
        assert isinstance(req_fin, FinancialsInput)

        req_hld = adapter.validate_python(
            {
                "modelo": "sotp_holding",
                "ticker": "itsa4",
                "participacoes": [
                    {
                        "nome": "Itaú",
                        "ticker": "itub4",
                        "quantidade_acoes": 3500.0,
                        "preco_mercado": 32.0,
                        "preco_justo_intrinseco": 40.0,
                    }
                ],
                "divida_liquida_holding": 1000.0,
                "num_acoes_holding": 10300.0,
            }
        )
        assert isinstance(req_hld, HoldingInput)

        req_sau = adapter.validate_python(
            {
                "modelo": "saude_ans",
                "ticker": "saud3",
                "receita_liquida": 10000.0,
                "sinistralidade_mlr_pct": 80.0,
                "ganhos_float": 200.0,
                "despesas_juros_fixa": 50.0,
                "ke": 12.5,
                "cresc_perp": 3.5,
                "num_acoes": 1000.0,
            }
        )
        assert isinstance(req_sau, SaudeInput)

        with pytest.raises(ValidationError):
            adapter.validate_python({"modelo": "multiplos_ev_ebitda", "ticker": "PETR4"})

    def test_valuation_result_and_validation_only_roundtrip(self):
        req = DCFInput(
            ticker="sapr4",
            fcff_componentes=FCFFComponents(fco=1200.0, juros_pagos=200.0, capex_projetado=700.0),
            taxas_crescimento=[6.0, 5.0, 4.0],
            wacc=11.0,
            cresc_perp=3.5,
            concessao=ConcessionConfig(prazo_concessao_anos=25, rab_indenizavel_mi=3000.0),
            divida=QuasiDebtInput(divida_financeira_liquida=4000.0, passivos_contingentes=300.0),
            growth_context=GrowthContextInput(
                historico_fcf=[450.0, 520.0, 600.0],
                market_share_dinamica="monopolio_regulado",
                decomposicao_g1=(3.5, 1.5, 1.0),
            ),
            telecom=TelecomGuardrailInput(ifrs16_expurgado=False),
            num_acoes=1511.0,
            audit=AuditMetadata(ano_base=2025, trimestre_itr=3, empresa="Sanepar", setor="Saneamento"),
        )
        res = ValuationResult(
            ticker="SAPR4",
            modelo="dcf_fcff",
            preco_justo=10.50,
            preco_teto=8.40,
            margem_seguranca=20.0,
            taxa_desconto_efetiva=11.0,
            cresc_perp_efetivo=3.5,
            num_acoes=1511.0,
            audit=req.audit,
            guardrails=GuardrailReport(
                ajustes=[
                    GuardrailAdjustment(
                        campo="wacc",
                        valor_informado=10.5,
                        valor_aplicado=11.0,
                        motivo="Piso NTN-B",
                    )
                ],
                alertas=[],
            ),
            projecoes=[
                ProjectionYear(ano=1, crescimento_pct=6.0, fluxo_projetado=670.0, valor_presente=603.6)
            ],
            cenarios=[
                ScenarioResult(
                    nome="cenario_ajustado",
                    descricao="Com quase-dívidas",
                    equity_value=15865.5,
                    preco_justo=10.50,
                    preco_teto=8.40,
                )
            ],
            bazin=BazinResult(
                dpa_projetado=0.50,
                dpa_bruto=0.50,
                dpa_liquido=0.50,
                pct_jcp=0.0,
                aliquota_irrf_jcp=15.0,
                taxa_padrao_pct=6.0,
                taxa_exigente_pct=8.0,
                preco_teto_bazin_6pct=8.33,
                preco_teto_bazin_8pct=6.25,
                yield_on_cost_no_preco_teto_modelo=5.95,
            ),
            growth_validation=GrowthValidationResult(
                cagr_historico_pct=15.47,
                decomposicao_g1=G1Decomposition(
                    ipca=3.5,
                    volume_setor=1.5,
                    market_share_pricing=1.0,
                    soma=6.0,
                    g1_adotado=6.0,
                    diferenca=0.0,
                ),
                convergencia_perpetuidade=True,
                status_coerencia="coerente",
            ),
            detalhes=DCFDetails(
                fclf_inicial_efetivo=632.0,
                soma_pv_fluxos=1800.0,
                terminal=TerminalValueResult(
                    fluxo_terminal=750.0,
                    valor_terminal_bruto=18000.0,
                    vp_terminal=13000.0,
                    fator_anuidade_finita=0.82,
                    vp_rab_indenizavel_em_t_mi=500.0,
                ),
                deficit_capex=0.0,
                provisao_queima_caixa=0.0,
                enterprise_value_bruto=14800.0,
                enterprise_value=14800.0,
                equity_value=10602.0,
                divida=QuasiDebtResult(
                    divida_financeira_liquida=4000.0,
                    passivos_contingentes_bruto=300.0,
                    passivos_contingentes_liquidos=198.0,
                    beneficio_fiscal_quase_divida_mi=102.0,
                    passivos_regulatorios=0.0,
                    ativo_regulatorio_mi=0.0,
                    outros_passivos_nao_dedutiveis=0.0,
                    outros_passivos_deduzidos=198.0,
                    divida_total_ajustada=4198.0,
                    usa_cenario_ajustado=True,
                ),
            ),
            inputs=req,
        )

        json_str = res.model_dump_json()
        parsed = ValuationResult.model_validate_json(json_str)
        assert isinstance(parsed.detalhes, DCFDetails)
        assert isinstance(parsed.inputs, DCFInput)
        assert parsed.detalhes.terminal.vp_rab_indenizavel_em_t_mi == 500.0

        val_only = ValidationOnlyResult(
            ticker="SAPR4",
            modelo="dcf_fcff",
            audit=req.audit,
            guardrails=res.guardrails,
            growth_validation=res.growth_validation,
            resumo_normalizacao={"fclf_inicial_efetivo": 632.0, "usa_cenario_ajustado": True},
        )
        assert val_only.resumo_normalizacao["usa_cenario_ajustado"] is True

    def test_details_discriminator_and_field_constraints(self):
        details_adapter = TypeAdapter(ValuationDetails)
        fin_det = details_adapter.validate_python(
            {
                "modelo": "gordon_ddm",
                "modelo_utilizado": "Banco",
                "vpa": 20.0,
                "roe_adotado_pct": 20.0,
                "ke_adotado_pct": 13.0,
                "p_vp_justo_gordon": 1.778,
                "spread_ke_g_pct": 9.0,
                "limite_spread_ke_g_pct": 10.5,
                "payout_sustentavel_pct": 50.0,
                "payout_sustentavel_teorico_pct": 80.0,
                "crescimento_sustentavel_payout_adotado_pct": 10.0,
                "lpa_projetado": 4.0,
                "dpa_ano_base": 2.0,
                "total_proventos_ano_mi": 18000.0,
            }
        )
        assert isinstance(fin_det, FinancialsDetails)

        with pytest.raises(ValidationError):
            AuditMetadata(ano_base=2025, trimestre_itr=5)

        with pytest.raises(ValidationError):
            WACCInput(ntnb_real=6.0, beta=0.5, equity_ratio=1.5)

        w_in = WACCInput(ntnb_real=6.0, beta=0.5)
        assert w_in.ipca == 3.5
        assert w_in.erp == 5.5

        w_out = WACCResult(
            rf_nominal=9.71,
            ke=12.46,
            kd_liquido=None,
            equity_ratio=1.0,
            debt_ratio=0.0,
            wacc=12.46,
        )
        assert w_out.debt_ratio == 0.0

        b_in = BazinInput(dpa=1.0, preco_teto_modelo=10.0)
        assert b_in.taxa_padrao == 0.06
        assert b_in.taxa_exigente == 0.08

        # Verify unused detail schemas construct cleanly too
        h_det = HoldingDetails(
            total_mercado_bruto_mi=100.0,
            total_intrinseco_bruto_mi=120.0,
            divida_liquida_holding_mi=10.0,
            despesas_adm_holding_anual_mi=1.0,
            vp_despesas_adm_holding_mi=10.0,
            vazamento_pis_cofins_jcp_mi=0.5,
            taxa_desconto_holding_ke_pct=12.0,
            nav_mercado_liquido_mi=80.0,
            nav_intrinseco_liquido_mi=100.0,
            desconto_holding_adotado_pct=20.0,
            desconto_holding_residual_intrinseco_pct=10.0,
            desconto_holding_residual_mercado_pct=8.0,
            dpa_holding_projetado=0.5,
            participacoes=[
                ResolvedStakeResult(
                    nome="Itaú",
                    ticker="ITUB4",
                    quantidade_acoes_mi=10.0,
                    preco_mercado=10.0,
                    preco_justo_intrinseco=12.0,
                    fonte_preco_intrinseco="valuation_ref",
                    valor_mercado_bruto_mi=100.0,
                    valor_intrinseco_bruto_mi=120.0,
                    dpa_recebido_pela_holding=0.6,
                    proventos_totais_mi=6.0,
                )
            ],
        )
        assert h_det.modelo == "sotp_holding"

        s_det = SaudeDetails(
            receita_liquida_mi=1000.0,
            sinistralidade_mlr_pct=75.0,
            despesas_adm_comerciais_pct=12.0,
            fator_capital_ans_k_pct=10.0,
            ganhos_float_mi=20.0,
            despesas_juros_fixa_mi=5.0,
            resultado_financeiro_liquido_mi=15.0,
            rf_nominal_pct=9.71,
            lucro_liquido_projetado_mi=95.7,
            retencao_reserva_solvencia_ans_mi=3.0,
            lucro_distribuivel_mi=92.7,
            reserva_livre_acumulada_mi=40.0,
            fcfe_regulatorio_terminal_mi=110.0,
            payout_sustentavel_pct=60.0,
            dpa_ano_base=0.5,
        )
        assert s_det.modelo == "saude_ans"

        # IndividualHoldingSnapshot check
        ind = IndividualHoldingSnapshot(
            dt_refer="2025-12-31",
            caixa_total_liquidez_mi=100.0,
            divida_bruta_ex_ifrs16_mi=500.0,
            divida_liquida_ex_ifrs16_mi=400.0,
            despesas_gerais_adm_anual_dfp_mi=50.0,
            dividendos_jcp_recebidos_anual_dfp_mi=3000.0,
        )
        assert ind.divida_liquida_ex_ifrs16_mi == 400.0
