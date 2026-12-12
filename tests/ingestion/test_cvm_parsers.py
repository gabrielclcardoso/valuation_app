"""Testes unitários puros (sem I/O) para os parsers contábeis CVM."""

import pytest

from valuation_engine.ingestion.cvm_parsers import (
    parse_balance_sheet,
    parse_capital_structure,
    parse_dre_and_dfc,
)
from valuation_engine.schemas.ingestion import (
    BalanceSheetSnapshot,
    CapitalStructure,
    PeriodFinancials,
)


def _row(
    cd: str,
    ds: str,
    vl: float,
    *,
    escala: str = "MIL",
    dt_refer: str = "2025-12-31",
    dt_fim: str = "2025-12-31",
) -> dict[str, str]:
    return {
        "CD_CONTA": cd,
        "DS_CONTA": ds,
        "VL_CONTA": str(vl),
        "ESCALA_MOEDA": escala,
        "DT_REFER": dt_refer,
        "DT_FIM_EXERC": dt_fim,
    }


class TestParseCapitalStructure:
    def test_none_input_returns_none(self):
        assert parse_capital_structure(None) is None
        assert parse_capital_structure({}) is None

    def test_detects_unidade_scale(self):
        cap = parse_capital_structure(
            {
                "DT_REFER": "2025-12-31",
                "VERSAO": "2",
                "QT_ACAO_ORDIN_CAP_INTEGR": "503735259",
                "QT_ACAO_PREF_CAP_INTEGR": "1007470268",
                "QT_ACAO_TOTAL_CAP_INTEGR": "1511205527",
                "QT_ACAO_ORDIN_TESOURO": "1000000",
                "QT_ACAO_PREF_TESOURO": "205527",
                "QT_ACAO_TOTAL_TESOURO": "1205527",
            }
        )
        assert isinstance(cap, CapitalStructure)
        assert cap.versao == 2
        assert cap.escala_acoes_detectada == "UNIDADE"
        assert cap.acoes_total_emitidas_mi == pytest.approx(1511.2055, abs=1e-4)
        assert cap.acoes_tesouraria_mi == pytest.approx(1.2055, abs=1e-4)
        assert cap.acoes_ex_tesouraria_mi == pytest.approx(1510.0, abs=1e-4)

    def test_detects_milhar_scale(self):
        cap = parse_capital_structure(
            {
                "DT_REFER": "2026-06-30",
                "VERSAO": "1",
                "QT_ACAO_ORDIN_CAP_INTEGR": "3853600",
                "QT_ACAO_PREF_CAP_INTEGR": "7360100",
                "QT_ACAO_TOTAL_CAP_INTEGR": "11213700",
                "QT_ACAO_ORDIN_TESOURO": "0",
                "QT_ACAO_PREF_TESOURO": "6400",
                "QT_ACAO_TOTAL_TESOURO": "6400",
            }
        )
        assert cap is not None
        assert cap.escala_acoes_detectada == "MILHAR"
        assert cap.acoes_on_total_mi == pytest.approx(3853.6, abs=1e-4)
        assert cap.acoes_pn_ex_tesouraria_mi == pytest.approx(7353.7, abs=1e-4)
        assert cap.acoes_ex_tesouraria_mi == pytest.approx(11207.3, abs=1e-4)


class TestParseBalanceSheet:
    def test_empty_both_returns_none(self):
        assert parse_balance_sheet([], [], "con", 100.0) is None

    def test_corporate_ifrs16_cpc25_actuarial_regulatory_and_vpa(self):
        bpa = [
            _row("1.01.01", "Caixa e Equivalentes de Caixa", 1_000_000),
            _row("1.01.02", "Aplicações Financeiras", 500_000),
            _row("1.02.01.05", "Ativo Financeiro Setorial", 200_000),
        ]
        bpp = [
            _row("2.01.04", "Empréstimos e Financiamentos", 1_200_000),
            _row("2.01.04.03", "Financiamento por Arrendamento", 200_000),
            _row("2.01.05.01", "Passivo de Arrendamento Mercantil", 50_000),
            _row("2.01.05.02", "Passivo Regulatório", 600_000),
            _row("2.02.01", "Empréstimos e Financiamentos", 4_000_000),
            _row("2.02.01.03", "Arrendamento Mercantil", 500_000),
            _row("2.02.02.01", "Passivos de Arrendamento", 100_000),
            _row("2.02.04.01", "Provisões Fiscais Previdenciárias Trabalhistas e Cíveis", 1_000_000),
            _row("2.02.04.01.01", "Provisões Fiscais", 300_000),
            _row("2.02.04.01.02", "Provisões Trabalhistas", 500_000),
            _row("2.02.04.01.03", "Provisões Cíveis", 200_000),
            _row("2.02.04.02.04", "Provisões para Plano de Aposentadoria e Assistência Médica", 800_000),
            _row("2.03", "Patrimônio Líquido", 10_000_000),
            _row("2.03.09", "Participação dos Acionistas Não Controladores", 500_000),
        ]

        bp = parse_balance_sheet(bpa, bpp, "con", num_acoes_ex_tes_mi=1000.0)
        assert isinstance(bp, BalanceSheetSnapshot)
        assert bp.is_bank_schema is False
        assert bp.caixa_e_equivalentes_mi == 1000.0
        assert bp.aplicacoes_financeiras_cp_mi == 500.0
        assert bp.caixa_total_liquidez_mi == 1500.0

        # Debt ex-IFRS 16: CP = 1200 - 200 = 1000; LP = 4000 - 500 = 3500
        assert bp.divida_cp_ex_ifrs16_mi == 1000.0
        assert bp.divida_lp_ex_ifrs16_mi == 3500.0
        assert bp.divida_bruta_ex_ifrs16_mi == 4500.0

        # Leases: CP = 200 + 50 = 250; LP = 500 + 100 = 600; total = 850
        assert bp.passivo_arrendamento_ifrs16_cp_mi == 250.0
        assert bp.passivo_arrendamento_ifrs16_lp_mi == 600.0
        assert bp.passivo_arrendamento_ifrs16_total_mi == 850.0
        assert bp.divida_bruta_com_ifrs16_mi == 5350.0
        assert bp.divida_liquida_ex_ifrs16_mi == 3000.0
        assert bp.divida_liquida_com_ifrs16_mi == 3850.0

        # CPC 25 & split
        assert bp.provisoes_contingencias_cpc25_mi == 1000.0
        assert bp.provisoes_fiscais_mi == 300.0
        assert bp.provisoes_trabalhistas_civeis_mi == 700.0
        assert bp.pct_contingencia_dedutivel_cvm == 70.0

        # Actuarial & regulatory net
        assert bp.passivo_atuarial_previdencia_mi == 800.0
        assert bp.passivo_regulatorio_bruto_mi == 600.0
        assert bp.ativo_regulatorio_bruto_mi == 200.0
        assert bp.passivo_regulatorio_liquido_mi == 400.0

        # Equity & VPA
        assert bp.patrimonio_liquido_consolidado_mi == 10000.0
        assert bp.participacao_nao_controladores_mi == 500.0
        assert bp.patrimonio_liquido_controlador_mi == 9500.0
        assert bp.vpa_controlador_rs == 9.5
        assert len(bp.detalhes_passivo) > 0

    def test_bank_cosif_schema_and_unidade_currency_scale(self):
        # Escala UNIDADE: valores em reais inteiros (1_000_000 = 1 Mi)
        bpa = [
            _row("1.01", "Caixa e Equivalentes de Caixa", 50_000_000_000, escala="UNIDADE"),
            _row("1.02", "Ativos Financeiros", 300_000_000_000, escala="UNIDADE"),
        ]
        bpp = [
            _row("2.01", "Passivos Financeiros", 200_000_000_000, escala="UNIDADE"),
            _row("2.04.01", "Provisões Fiscais", 2_000_000_000, escala="UNIDADE"),
            _row("2.07", "Patrimônio Líquido Consolidado", 80_000_000_000, escala="UNIDADE"),
            _row("2.07.01", "Patrimônio Líquido Atribuído ao Controlador", 78_000_000_000, escala="UNIDADE"),
            _row("2.07.02", "Participação de Acionistas Não Controladores", 2_000_000_000, escala="UNIDADE"),
            _row("2.07.09", "Provisões Trabalhistas em Reserva de PL", 999_000_000, escala="UNIDADE"),
        ]

        bp = parse_balance_sheet(bpa, bpp, "con", num_acoes_ex_tes_mi=5000.0)
        assert bp is not None
        assert bp.is_bank_schema is True
        assert bp.caixa_e_equivalentes_mi == 50000.0
        assert bp.aplicacoes_financeiras_cp_mi == 0.0
        assert bp.divida_bruta_ex_ifrs16_mi == 0.0
        # 2.07.09 ignored because it sits inside bank PL (2.07/2.08)
        assert bp.provisoes_contingencias_cpc25_mi == 2000.0
        assert bp.patrimonio_liquido_consolidado_mi == 80000.0
        assert bp.participacao_nao_controladores_mi == 2000.0
        assert bp.patrimonio_liquido_controlador_mi == 78000.0
        assert bp.vpa_controlador_rs == 15.6

    def test_sapr_fallback_provisions_excludes_desmobilizacao_and_pessoal(self):
        bpa = [_row("1.01.01", "Caixa", 100_000)]
        bpp = [
            _row("2.02.04.02.01", "Provisão para Desmobilização de Ativos", 900_000),
            _row("2.02.04.02.02", "Provisão de Pessoal", 50_000),
            _row("2.02.04.02.05", "Outras Provisões para Riscos", 450_000),
            _row("2.03", "Patrimônio Líquido", 5_000_000),
        ]
        bp = parse_balance_sheet(bpa, bpp, "ind", num_acoes_ex_tes_mi=500.0)
        assert bp is not None
        assert bp.provisoes_contingencias_cpc25_mi == 450.0

    def test_cpfe3_like_related_party_debt_and_net_hedge_derivatives(self):
        bpa = [
            _row("1.01.01", "Caixa e Equivalentes de Caixa", 4_000_000),
            _row("1.01.01.01", "Derivativos de Liquidez Imediata", 999_000),  # excluído: 1.01.01*
            _row("1.01.02", "Aplicações Financeiras", 535_041),
            _row("1.01.08.03.02", "Derivativos", 414),  # ativo derivativo CP: 0.414 Mi
            _row("1.01.08.09", "Instrumentos Derivativos para Trading", 500_000),  # excluído: trading sem hedge
            _row("1.02.01.10", "Instrumentos Financeiros Derivativos", 384_207),  # pai deduplicado com filho
            _row("1.02.01.10.03", "Derivativos", 384_207),  # ativo derivativo LP: 384.207 Mi
        ]
        bpp = [
            _row("2.01.04", "Empréstimos e Financiamentos", 5_996_663),
            _row("2.01.04.09", "Derivativos Embutidos em Empréstimos", 100_000),  # excluído: 2.01.04.*
            _row("2.01.05.01", "Passivos com Partes Relacionadas", 6_447),  # Mútuo CP: 6.447 Mi
            _row("2.01.05.01.03", "Derivativos com Partes Relacionadas", 6_447),  # excluído: filho de 2.01.05.01.
            _row("2.01.05.02.04", "Derivativos", 55_452),  # passivo derivativo CP: 55.452 Mi
            _row("2.02.01", "Empréstimos e Financiamentos", 25_470_090),
            _row("2.02.01.09", "Derivativos em Financiamentos LP", 200_000),  # excluído: 2.02.01.*
            _row("2.02.02.01", "Passivos com Partes Relacionadas", 6_397_965),  # Mútuo LP: 6,397.965 Mi
            _row("2.02.02.01.02", "Derivativos Partes Relacionadas LP", 50_000),  # excluído: filho de 2.02.02.01.
            _row("2.02.02.02.05", "Derivativos", 397_845),  # passivo derivativo LP: 397.845 Mi
            _row("2.02.02.09", "Derivativos para Trading", 300_000),  # excluído: trading sem hedge
            _row("2.03", "Patrimônio Líquido", 20_000_000),
            _row("2.03.05", "Ajuste de Derivativos no PL", 800_000),  # excluído: 2.03
        ]

        bp = parse_balance_sheet(bpa, bpp, "con", num_acoes_ex_tes_mi=1152.25)
        assert bp is not None
        assert bp.caixa_total_liquidez_mi == 4535.04
        # CP = 5996.663 + 6.447 + 55.452 - 0.414 = 6058.148 -> 6058.15
        assert bp.divida_cp_ex_ifrs16_mi == 6058.15
        # LP = 25470.090 + 6397.965 + 397.845 - 384.207 = 31881.693 -> 31881.69
        assert bp.divida_lp_ex_ifrs16_mi == 31881.69
        assert bp.divida_bruta_ex_ifrs16_mi == 37939.84
        assert bp.divida_liquida_ex_ifrs16_mi == 33404.80
        assert bp.divida_liquida_com_ifrs16_mi == 33404.80

    def test_net_derivative_assets_reduce_net_debt_and_keep_hedge_trading(self):
        bpa = [
            _row("1.01.01", "Caixa e Equivalentes de Caixa", 50_000),
            _row("1.02.01.10", "Derivativos de Hedge Trading", 80_000),  # incluído porque contém "hedge"
        ]
        bpp = [
            _row("2.01.04", "Empréstimos e Financiamentos", 100_000),
            _row("2.02.01", "Empréstimos e Financiamentos", 20_000),
            _row("2.02.02.02", "Derivativos", 10_000),
            _row("2.02.02.09", "Derivativos Trading", 99_000),  # excluído: trading sem hedge
            _row("2.03", "Patrimônio Líquido", 500_000),
        ]

        bp = parse_balance_sheet(bpa, bpp, "con", num_acoes_ex_tes_mi=100.0)
        assert bp is not None
        assert bp.divida_cp_ex_ifrs16_mi == 100.0
        # LP: 20.0 + (10.0 - 80.0) = -50.0 (não deve sofrer clamp em zero!)
        assert bp.divida_lp_ex_ifrs16_mi == -50.0
        assert bp.divida_bruta_ex_ifrs16_mi == 50.0
        assert bp.divida_liquida_ex_ifrs16_mi == 0.0

    def test_tims3_like_actuarial_inside_cpc25_not_double_counted(self):
        bpa = [_row("1.01.01", "Caixa", 2_000_000)]
        bpp = [
            _row("2.02.04.01", "Provisões Fiscais Previdenciárias Trabalhistas e Cíveis", 1_487_682),
            _row("2.02.04.01.01", "Provisões Fiscais", 879_760),
            _row("2.02.04.01.02", "Provisões Previdenciárias e Trabalhistas", 180_810),
            _row("2.02.04.01.03", "Provisões para Benefícios a Empregados", 4_485),
            _row("2.02.04.01.04", "Provisões Cíveis", 422_627),
            _row("2.03", "Patrimônio Líquido", 25_000_000),
        ]

        bp = parse_balance_sheet(bpa, bpp, "con", num_acoes_ex_tes_mi=2420.0)
        assert bp is not None
        assert bp.passivo_atuarial_previdencia_mi == 4.49
        # 1487.682 - 4.485 = 1483.197 -> 1483.20 (sem dupla contagem)
        assert bp.provisoes_contingencias_cpc25_mi == 1483.20
        assert bp.provisoes_fiscais_mi == 879.76
        assert bp.provisoes_trabalhistas_civeis_mi == 603.44
        assert bp.pct_contingencia_dedutivel_cvm == 40.68


class TestParseDreAndDfc:
    def test_empty_both_returns_none(self):
        assert parse_dre_and_dfc([], [], "con", "2025") is None

    def test_dfc_only_preserves_individual_holding_parsing(self):
        dfc_only = [
            _row("6.01", "Caixa Líquido Atividades Operacionais", 120_000),
            _row("6.01.02.01", "Recebimento de Dividendos e JCP", 3_400_000),
            _row("6.03.01", "Dividendos Pagos", -2_900_000),
        ]
        parsed = parse_dre_and_dfc([], dfc_only, "ind", "2025")
        assert isinstance(parsed, PeriodFinancials)
        assert parsed.escopo == "ind"
        assert parsed.receita_liquida_mi == 0.0
        assert parsed.fco_reportado_mi == 120.0
        assert parsed.dividendos_jcp_recebidos_mi == 3400.0
        assert parsed.dividendos_jcp_pagos_mi == 2900.0

    def test_dre_only_does_not_return_none(self):
        dre_only = [
            _row("3.01", "Receita de Venda de Bens e/ou Serviços", 1_000_000),
            _row("3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", 300_000),
            _row("3.11", "Lucro/Prejuízo do Período", 200_000),
        ]
        parsed = parse_dre_and_dfc(dre_only, [], "con", "2025", pl_controlador_ref_mi=1000.0)
        assert parsed is not None
        assert parsed.receita_liquida_mi == 1000.0
        assert parsed.ebit_mi == 300.0
        assert parsed.roe_contabil_pct == 20.0
        assert parsed.fcff_contabil_com_ifrs16_mi == 0.0

    def test_dre_and_dfc_fcff_derivation_with_fco_interest_and_leases(self):
        dre = [
            _row("3.01", "Receita Líquida", 7_200_000),
            _row("3.03", "Resultado Bruto", 3_600_000),
            _row("3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", 2_400_000),
            _row("3.06", "Resultado Financeiro", -300_000),
            _row("3.06.02", "Despesas Financeiras", -400_000),
            _row("3.07", "Resultado Antes dos Tributos sobre o Lucro", 2_100_000),
            _row("3.08", "Imposto de Renda e Contribuição Social", -600_000),
            _row("3.09", "Lucro Líquido Consolidado do Período", 1_500_000),
            _row("3.09.01", "Atribuído a Sócios da Empresa Controladora", 1_450_000),
        ]
        dfc = [
            _row("6.01", "Caixa Líquido Atividades Operacionais", 3_500_000),
            _row("6.01.01.02", "Depreciações e Amortizações", 600_000),
            _row("6.01.02.05", "Juros Pagos", -200_000),
            _row("6.02.01", "Aquisição de Imobilizado", -1_500_000),
            _row("6.02.02", "Aquisição de Intangível", -500_000),
            _row("6.02.03", "Venda de Imobilizado", 100_000),
            _row("6.03.04", "Pagamento de Juros de Arrendamento Mercantil", -50_000),
            _row("6.03.05", "Amortização de Principal de Arrendamento", -150_000),
            _row("6.03.06", "Dividendos Pagos", -400_000),
        ]

        parsed = parse_dre_and_dfc(dre, dfc, "con", "2025", pl_controlador_ref_mi=10_000.0)
        assert parsed is not None
        assert parsed.ebit_mi == 2400.0
        assert parsed.depreciacao_amortizacao_mi == 600.0
        assert parsed.ebitda_contabil_aprox_mi == 3000.0
        assert parsed.lucro_liquido_controlador_mi == 1450.0
        assert parsed.roe_contabil_pct == 14.5

        assert parsed.juros_pagos_no_fco is True
        assert parsed.juros_pagos_fco_mi == 200.0
        assert parsed.capex_imobilizado_intangivel_mi == 2000.0
        assert parsed.juros_arrendamento_pagos_mi == 50.0
        assert parsed.principal_arrendamento_pago_mi == 150.0
        assert parsed.desembolso_total_arrendamento_mi == 200.0
        assert parsed.dividendos_jcp_pagos_mi == 400.0

        # FCFF com IFRS 16 = 3500 + 200 * (1 - 0.34) - 2000 = 1632.0
        assert parsed.fcff_contabil_com_ifrs16_mi == 1632.0
        # FCFF ex-IFRS 16 = 1632.0 - 200.0 = 1432.0
        assert parsed.fcff_contabil_ex_ifrs16_mi == 1432.0

    def test_itub4_like_dfc_da_excludes_custo_amortizado_and_clamps_ebitda(self):
        dre = [
            _row("3.01", "Receita de Intermediação Financeira", 200_000_000),
            _row("3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", 50_250_000),
            _row("3.11", "Lucro Líquido do Período", 40_000_000),
        ]
        dfc = [
            _row("6.01", "Caixa Líquido Atividades Operacionais", 60_000_000),
            _row("6.01.01.08", "Depreciações e Amortizações", 7_386_000),
            _row(
                "6.01.01.16",
                "Resultado de Juros e Variação Cambial de Ativos Financeiros ao Custo Amortizado",
                -39_094_000,
            ),
            _row("6.01.01.17", "Receitas Amortizadas Diferidas", -500_000),
            _row("6.01.01.18", "Despesas a Amortizar", -200_000),
        ]

        parsed = parse_dre_and_dfc(dre, dfc, "con", "2025", pl_controlador_ref_mi=200_000.0)
        assert parsed is not None
        assert parsed.ebit_mi == 50250.0
        assert parsed.depreciacao_amortizacao_mi == 7386.0
        assert parsed.ebitda_contabil_aprox_mi == 57636.0

        # Guarda max(0.0, d_and_a): mesmo que D&A venha negativo na DFC, EBITDA não fica abaixo do EBIT
        dfc_neg = [
            _row("6.01", "Caixa Líquido Atividades Operacionais", 1_200_000),
            _row("6.01.01.08", "Depreciações e Amortizações", -100_000),
        ]
        dre_pos = [
            _row("3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", 1_000_000),
        ]
        parsed_guard = parse_dre_and_dfc(dre_pos, dfc_neg, "con", "2025")
        assert parsed_guard is not None
        assert parsed_guard.ebit_mi == 1000.0
        assert parsed_guard.ebitda_contabil_aprox_mi == 1000.0
