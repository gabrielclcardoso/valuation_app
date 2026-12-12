"""Testes de integração do pipeline CVM com ZIPs sintéticos e `prepare_company_dossier`."""

import zipfile
from pathlib import Path

import pytest

from valuation_engine.ingestion import (
    fetch_cvm_accounting_data,
    prepare_company_dossier,
)
from valuation_engine.schemas.ingestion import (
    CvmAccountingDossier,
    PreparedDossier,
)


def _build_mock_cvm_zip(zip_path: Path, prefix: str, year: int, is_itr: bool = False) -> None:
    dt_ref = f"{year}-06-30" if is_itr else f"{year}-12-31"
    dt_prev = f"{year - 1}-12-31"
    with zipfile.ZipFile(zip_path, "w") as zf:
        meta_csv = (
            "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM\n"
            f"76.484.013/0001-45;{dt_ref};1;CIA SANEAMENTO DO PARANA - SANEPAR;018627\n"
            f"61.532.644/0001-15;{dt_ref};1;ITAÚSA S.A.;007617\n"
        )
        zf.writestr(f"{prefix}_cia_aberta_{year}.csv", meta_csv.encode("latin-1"))

        cap_csv = (
            "CNPJ_CIA;DT_REFER;VERSAO;QT_ACAO_ORDIN_CAP_INTEGR;QT_ACAO_PREF_CAP_INTEGR;"
            "QT_ACAO_TOTAL_CAP_INTEGR;QT_ACAO_ORDIN_TESOURO;QT_ACAO_PREF_TESOURO;QT_ACAO_TOTAL_TESOURO\n"
            f"76.484.013/0001-45;{dt_ref};1;503735259;1007470268;1511205527;0;0;0\n"
            f"61.532.644/0001-15;{dt_ref};1;3853600;7360100;11213700;0;6400;6400\n"
        )
        zf.writestr(f"{prefix}_cia_aberta_composicao_capital_{year}.csv", cap_csv.encode("latin-1"))

        hdr = (
            "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;"
            "ORDEM_EXERC;DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA\n"
        )
        # CON vazio para testar fallback con -> ind
        zf.writestr(f"{prefix}_cia_aberta_BPA_con_{year}.csv", hdr.encode("latin-1"))
        zf.writestr(f"{prefix}_cia_aberta_BPP_con_{year}.csv", hdr.encode("latin-1"))
        zf.writestr(f"{prefix}_cia_aberta_DRE_con_{year}.csv", hdr.encode("latin-1"))
        zf.writestr(f"{prefix}_cia_aberta_DFC_MI_con_{year}.csv", hdr.encode("latin-1"))

        bpa_ind = (
            hdr
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPA;REAL;MIL;ÚLTIMO;;{dt_ref};1.01.01;Caixa e Equivalentes de Caixa;4662450;S\n"
            + f"61.532.644/0001-15;{dt_ref};1;ITAUSA;007617;BPA;REAL;MIL;ÚLTIMO;;{dt_ref};1.01.01;Caixa e Equivalentes de Caixa;3000000;S\n"
        )
        zf.writestr(f"{prefix}_cia_aberta_BPA_ind_{year}.csv", bpa_ind.encode("latin-1"))

        bpp_ind = (
            hdr
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.01.04;Empréstimos e Financiamentos;1247010;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.01.04.03;Financiamento por Arrendamento;138890;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.01.05.02.09;Passivo Regulatório;3305438;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.02.01;Empréstimos e Financiamentos;6003010;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.02.01.03;Financiamento por Arrendamento;386790;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.02.04.01;Provisões Fiscais Previdenciárias Trabalhistas e Cíveis;1000000;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.02.04.01.01;Provisões Fiscais;300000;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.02.04.01.02;Provisões Trabalhistas;700000;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.02.04.02.04;Provisões para Plano de Aposentadoria e Assistência Médica;1100000;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.03;Patrimônio Líquido;12103880;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.03.01;Capital Social Realizado;5996137;S\n"
            + f"61.532.644/0001-15;{dt_ref};1;ITAUSA;007617;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.01.04;Empréstimos e Financiamentos;4000000;S\n"
            + f"61.532.644/0001-15;{dt_ref};1;ITAUSA;007617;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.03;Patrimônio Líquido;93790000;S\n"
        )
        zf.writestr(f"{prefix}_cia_aberta_BPP_ind_{year}.csv", bpp_ind.encode("latin-1"))

        dre_ind = (
            hdr
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.01;Receita de Venda de Bens e/ou Serviços;7200000;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.05;Resultado Antes do Resultado Financeiro e dos Tributos;2400000;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.11;Lucro/Prejuízo do Período;2000000;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DRE;REAL;MIL;PENÚLTIMO;{year-1}-01-01;{dt_prev};3.01;Receita de Venda de Bens e/ou Serviços;6800000;S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DRE;REAL;MIL;PENÚLTIMO;{year-1}-01-01;{dt_prev};3.11;Lucro/Prejuízo do Período;1600000;S\n"
            + f"61.532.644/0001-15;{dt_ref};1;ITAUSA;007617;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.04.02;Despesas Gerais e Administrativas;-180000;S\n"
            + f"61.532.644/0001-15;{dt_ref};1;ITAUSA;007617;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.11;Lucro/Prejuízo do Período;14000000;S\n"
        )
        zf.writestr(f"{prefix}_cia_aberta_DRE_ind_{year}.csv", dre_ind.encode("latin-1"))

        # Valores crescem com o ano para produzir 3 anos distintos e CAGR positivo
        fco_curr = 3500000 if year >= 2025 else 3000000
        fco_prev = 3000000 if year >= 2025 else 2600000
        capex_curr = -2000000 if year >= 2025 else -1800000
        capex_prev = -1800000 if year >= 2025 else -1600000
        dfc_ind = (
            hdr
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DFC;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};6.01;Caixa Líquido Atividades Operacionais;{fco_curr};S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DFC;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};6.01.01.02;Depreciações e Amortizações;600000;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DFC;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};6.02.01;Aplicação no Imobilizado e Intangível;{capex_curr};N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DFC;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};6.03.04;Pagamentos de Arrendamentos Mercantis;-150000;N\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DFC;REAL;MIL;PENÚLTIMO;{year-1}-01-01;{dt_prev};6.01;Caixa Líquido Atividades Operacionais;{fco_prev};S\n"
            + f"76.484.013/0001-45;{dt_ref};1;SANEPAR;018627;DFC;REAL;MIL;PENÚLTIMO;{year-1}-01-01;{dt_prev};6.02.01;Aplicação no Imobilizado e Intangível;{capex_prev};N\n"
            + f"61.532.644/0001-15;{dt_ref};1;ITAUSA;007617;DFC;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};6.01;Caixa Líquido Atividades Operacionais;100000;S\n"
            + f"61.532.644/0001-15;{dt_ref};1;ITAUSA;007617;DFC;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};6.01.02.01;Dividendos e Juros sobre o Capital Próprio Recebidos;9500000;N\n"
        )
        zf.writestr(f"{prefix}_cia_aberta_DFC_MI_ind_{year}.csv", dfc_ind.encode("latin-1"))


class TestCvmPipelineIntegration:
    def test_synthetic_zip_con_to_ind_fallback_history_and_reference_year(self, tmp_path: Path):
        _build_mock_cvm_zip(tmp_path / "dfp_cia_aberta_2025.zip", "dfp", 2025, is_itr=False)
        _build_mock_cvm_zip(tmp_path / "dfp_cia_aberta_2024.zip", "dfp", 2024, is_itr=False)
        _build_mock_cvm_zip(tmp_path / "itr_cia_aberta_2026.zip", "itr", 2026, is_itr=True)

        # Usando reference_year injetável = 2026 (ano_dfp=2025, ano_itr=2026)
        sapr = fetch_cvm_accounting_data("SAPR4", cache_dir=tmp_path, reference_year=2026)
        assert isinstance(sapr, CvmAccountingDossier)
        assert sapr.cd_cvm == "018627"
        assert sapr.ano_base_dfp == 2025
        assert sapr.ano_itr == 2026
        assert sapr.trimestre_itr == 2
        assert sapr.capital_social is not None
        assert sapr.capital_social.escala_acoes_detectada == "UNIDADE"
        assert sapr.capital_social.acoes_ex_tesouraria_mi == pytest.approx(1511.2055, abs=1e-3)

        bp = sapr.balanco_itr_recente
        assert bp is not None
        assert bp.escopo == "ind"
        assert bp.divida_bruta_ex_ifrs16_mi == pytest.approx(6724.34, abs=1e-2)
        assert bp.passivo_arrendamento_ifrs16_total_mi == pytest.approx(525.68, abs=1e-2)
        assert bp.divida_liquida_ex_ifrs16_mi == pytest.approx(6724.34 - 4662.45, abs=1e-2)
        assert bp.provisoes_contingencias_cpc25_mi == pytest.approx(1000.0, abs=1e-2)
        assert bp.pct_contingencia_dedutivel_cvm == pytest.approx(70.0, abs=1e-2)
        assert bp.passivo_atuarial_previdencia_mi == pytest.approx(1100.0, abs=1e-2)
        assert bp.passivo_regulatorio_liquido_mi == pytest.approx(3305.44, abs=1e-2)

        # 3-year history & CAGR (2023=1000, 2024=1200, 2025=1500)
        assert sapr.resumo_series_dcf.anos == [2023, 2024, 2025]
        assert sapr.resumo_series_dcf.historico_fcff_com_ifrs16_mi == [1000.0, 1200.0, 1500.0]
        assert sapr.resumo_series_dcf.cagr_fcff_com_ifrs16_pct == pytest.approx(22.47, abs=1e-2)
        assert sapr.itr_acumulado_ytd is not None
        assert sapr.itr_acumulado_ytd.periodo == "2T26 YTD (2026-06-30)"

    def test_holding_individual_snapshot_dfc_only_and_milhar_scale(self, tmp_path: Path):
        _build_mock_cvm_zip(tmp_path / "dfp_cia_aberta_2025.zip", "dfp", 2025, is_itr=False)
        _build_mock_cvm_zip(tmp_path / "dfp_cia_aberta_2024.zip", "dfp", 2024, is_itr=False)
        _build_mock_cvm_zip(tmp_path / "itr_cia_aberta_2026.zip", "itr", 2026, is_itr=True)

        itsa = fetch_cvm_accounting_data(
            "ITSA4", ano_dfp=2025, ano_itr=2026, cache_dir=tmp_path
        )
        assert itsa.capital_social is not None
        assert itsa.capital_social.escala_acoes_detectada == "MILHAR"
        assert itsa.capital_social.acoes_ex_tesouraria_mi == pytest.approx(11207.3, abs=0.1)
        assert itsa.balanco_itr_recente is not None
        assert itsa.balanco_itr_recente.vpa_controlador_rs == pytest.approx(
            93790.0 / 11207.3, abs=1e-2
        )

        # Controladora individual holding snapshot (DFC-only dividendos recebidos + G&A)
        ctrl = itsa.controladora_individual
        assert ctrl is not None
        assert ctrl.caixa_total_liquidez_mi == 3000.0
        assert ctrl.divida_bruta_ex_ifrs16_mi == 4000.0
        assert ctrl.divida_liquida_ex_ifrs16_mi == 1000.0
        assert ctrl.despesas_gerais_adm_anual_dfp_mi == 180.0
        assert ctrl.dividendos_jcp_recebidos_anual_dfp_mi == 9500.0

    def test_prepare_company_dossier_without_and_with_pdfs(self, tmp_path: Path):
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        reports_dir = tmp_path / "reports"
        reports_dir.mkdir()

        _build_mock_cvm_zip(cache_dir / "dfp_cia_aberta_2025.zip", "dfp", 2025, is_itr=False)
        _build_mock_cvm_zip(cache_dir / "dfp_cia_aberta_2024.zip", "dfp", 2024, is_itr=False)
        _build_mock_cvm_zip(cache_dir / "itr_cia_aberta_2026.zip", "itr", 2026, is_itr=True)

        dossier_no_pdf = prepare_company_dossier(
            "SAPR4",
            cache_dir=cache_dir,
            reports_dir=reports_dir,
            include_pdfs=False,
            reference_year=2026,
        )
        assert isinstance(dossier_no_pdf, PreparedDossier)
        assert dossier_no_pdf.ticker == "SAPR4"
        assert dossier_no_pdf.pdfs_locais is None

        dossier_with_pdf = prepare_company_dossier(
            "SAPR4",
            cache_dir=cache_dir,
            reports_dir=reports_dir,
            include_pdfs=True,
            reference_year=2026,
        )
        assert dossier_with_pdf.pdfs_locais is not None
        assert dossier_with_pdf.pdfs_locais.matched_pdfs_count == 0

    def test_unknown_ticker_raises_value_error(self, tmp_path: Path):
        _build_mock_cvm_zip(tmp_path / "dfp_cia_aberta_2025.zip", "dfp", 2025, is_itr=False)
        with pytest.raises(ValueError, match="Não foi possível localizar"):
            fetch_cvm_accounting_data(
                "XXXX3", ano_dfp=2025, ano_itr=2026, cache_dir=tmp_path
            )

    def test_historical_roe_populated_for_t_t1_t2_and_insurance_ga_and_rp_gating(self, tmp_path: Path):
        hdr = (
            "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;"
            "ORDEM_EXERC;DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA\n"
        )
        cap_hdr = (
            "CNPJ_CIA;DT_REFER;VERSAO;QT_ACAO_ORDIN_CAP_INTEGR;QT_ACAO_PREF_CAP_INTEGR;"
            "QT_ACAO_TOTAL_CAP_INTEGR;QT_ACAO_ORDIN_TESOURO;QT_ACAO_PREF_TESOURO;QT_ACAO_TOTAL_TESOURO\n"
        )

        def write_dfp(year: int, pl_curr: float, pl_prev: float, ll_curr: float, ll_prev: float) -> None:
            dt_ref = f"{year}-12-31"
            dt_prev = f"{year - 1}-12-31"
            with zipfile.ZipFile(tmp_path / f"dfp_cia_aberta_{year}.zip", "w") as zf:
                zf.writestr(
                    f"dfp_cia_aberta_{year}.csv",
                    (
                        "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM\n"
                        f"17.344.597/0001-94;{dt_ref};1;BB SEGURIDADE PARTICIPAÇÕES S.A.;022918\n"
                    ).encode("latin-1"),
                )
                zf.writestr(
                    f"dfp_cia_aberta_composicao_capital_{year}.csv",
                    (cap_hdr + f"17.344.597/0001-94;{dt_ref};1;2000000000;0;2000000000;0;0;0\n").encode("latin-1"),
                )
                for fn in ("BPA_con", "BPP_con", "DRE_con", "DFC_MI_con"):
                    zf.writestr(f"dfp_cia_aberta_{fn}_{year}.csv", hdr.encode("latin-1"))
                zf.writestr(
                    f"dfp_cia_aberta_BPA_ind_{year}.csv",
                    (
                        hdr
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;BPA;REAL;MIL;ÚLTIMO;;{dt_ref};1.01.01;Caixa e Equivalentes de Caixa;500000;S\n"
                    ).encode("latin-1"),
                )
                zf.writestr(
                    f"dfp_cia_aberta_BPP_ind_{year}.csv",
                    (
                        hdr
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.01.04;Empréstimos e Financiamentos;100000;S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.01.05.01;Passivos com Partes Relacionadas;80000;S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;BPP;REAL;MIL;ÚLTIMO;;{dt_ref};2.03;Patrimônio Líquido;{pl_curr};S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;BPP;REAL;MIL;PENÚLTIMO;;{dt_prev};2.03;Patrimônio Líquido;{pl_prev};S\n"
                    ).encode("latin-1"),
                )
                zf.writestr(
                    f"dfp_cia_aberta_DRE_ind_{year}.csv",
                    (
                        hdr
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.04;Despesas Administrativas;-21680;S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.04.02;Despesas com Serviços de Terceiros;0;S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.06;Resultado de Equivalência Patrimonial;5340918;S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.06.02;Despesas de Equivalência Patrimonial;0;S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DRE;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};3.13;Lucro/Prejuízo Consolidado do Período;{ll_curr};S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DRE;REAL;MIL;PENÚLTIMO;{year-1}-01-01;{dt_prev};3.13;Lucro/Prejuízo Consolidado do Período;{ll_prev};S\n"
                    ).encode("latin-1"),
                )
                zf.writestr(
                    f"dfp_cia_aberta_DFC_MI_ind_{year}.csv",
                    (
                        hdr
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DFC;REAL;MIL;ÚLTIMO;{year}-01-01;{dt_ref};6.01;Caixa Líquido Atividades Operacionais;400000;S\n"
                        + f"17.344.597/0001-94;{dt_ref};1;BBSE;022918;DFC;REAL;MIL;PENÚLTIMO;{year-1}-01-01;{dt_prev};6.01;Caixa Líquido Atividades Operacionais;350000;S\n"
                    ).encode("latin-1"),
                )

        write_dfp(2025, pl_curr=10_000_000, pl_prev=8_000_000, ll_curr=2_500_000, ll_prev=1_600_000)
        write_dfp(2024, pl_curr=8_000_000, pl_prev=5_000_000, ll_curr=1_600_000, ll_prev=1_000_000)

        dossier = fetch_cvm_accounting_data(
            "BBSE3", ano_dfp=2025, ano_itr=2026, cache_dir=tmp_path, reference_year=2026
        )
        assert dossier.historico_anual["2025"].roe_contabil_pct == 25.0
        assert dossier.historico_anual["2024"].roe_contabil_pct == 20.0
        assert dossier.historico_anual["2023"].roe_contabil_pct == 20.0
        assert dossier.historico_anual["2025"].equivalencia_patrimonial_mi == 5340.92
        assert dossier.controladora_individual is not None
        assert dossier.controladora_individual.despesas_gerais_adm_anual_dfp_mi == 21.68
        # DFC não possui mútuos -> 2.01.05.01 genérico (80M) excluído da dívida bruta
        assert dossier.balanco_dfp_anual is not None
        assert dossier.balanco_dfp_anual.divida_bruta_ex_ifrs16_mi == 100.0
