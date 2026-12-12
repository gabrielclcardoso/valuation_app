"""Testes unitários e de integração para o fatiador cirúrgico de PDFs."""

from pathlib import Path

import pymupdf

from valuation_engine.ingestion import pdf_slicer
from valuation_engine.ingestion.pdf_extractor import extract_pdf_pages, find_company_pdfs
from valuation_engine.ingestion.pdf_slicer import (
    clean_page_excerpt,
    format_full_page_text,
    slice_company_pdfs,
    slice_itr_dfp_notes,
    slice_release_pages,
)
from valuation_engine.schemas.ingestion import PdfDossier, PdfPageSlice


class TestCleanPageExcerpt:
    def test_collapses_blank_lines_and_truncates(self):
        raw = "\n\nLinha 1\n\n\n\nLinha 2\nLinha 3\nLinha 4\n"
        cleaned = clean_page_excerpt(raw, max_lines=3)
        assert "Linha 1\n\nLinha 2" in cleaned
        assert "[+2 linhas omitidas nesta página]" in cleaned


class TestReleaseAndNotesSlicing:
    def test_slice_release_pages_scores_and_ignores_toc(self):
        mock_release_pages = [
            "CAPA DO RELEASE 2T26 - SUMÁRIO .... .... .... ....",
            (
                "DESTAQUES FINANCEIROS E OPERACIONAIS 2T26\n"
                "Receita Líquida: 6.965,00 | 6.600,00 | +5,5%\n"
                "EBITDA-AL Normalizado: 2.802,00 | 2.600,00 | +7,8%\n"
                "Capex: 935,00 | 882,00 | +6,0%\n"
                "Fluxo de Caixa Operacional Livre (FCOL): 1.242,00 | 1.128,00 | +10,1%\n"
                "Dívida Líquida: 1.096,00 | Alavancagem: -0,10x\n"
            ),
            "Página institucional sobre prêmios de ESG sem tabelas financeiras.",
        ]

        slices = slice_release_pages(mock_release_pages)
        assert len(slices) == 1
        assert isinstance(slices[0], PdfPageSlice)
        assert slices[0].pagina == 2
        assert "EBITDA-AL" in slices[0].trecho
        assert any("EBITDA" in t for t in slices[0].topicos)

    def test_slice_itr_dfp_notes_skips_first_5_pages_and_matches_categories(self):
        mock_itr_pages = [
            "Pág 1 Capa ITR",
            "Pág 2 Balanço Bruto",
            "Pág 3 DRE Bruta",
            "Pág 4 DFC Bruta",
            "Pág 5 DMPL Bruta",
            (
                "Nota 23. Provisões para processos judiciais e administrativos (contingências)\n"
                "As perdas prováveis estão provisionadas conforme segue:\n"
                "Cível: 465.140 | Trabalhista: 187.191 | Tributária / Fiscal: 947.792\n"
                "Total consolidado: 1.600.123 em 06/2026 vs 1.559.687 em 12/2025.\n"
            ),
            "Nota 24. Fornecedores comerciais diversos sem relevância para quase-dívida.",
        ]

        slices = slice_itr_dfp_notes(mock_itr_pages)
        assert len(slices) == 1
        assert slices[0].pagina == 6
        assert "Provisões e Contingências" in slices[0].topicos[0]

    def test_release_and_notes_slicing_never_emit_truncation_marker(self):
        long_table_lines = [
            f"Linha Financeira {i:02d}  {1000 + i:,}  {900 + i:,}  +{i % 9 + 1},2%".replace(",", ".")
            for i in range(1, 80)
        ]
        long_release_page = (
            "Sumário Executivo\n"
            "EBITDA-AL Normalizado: R$ 2.802 milhões | Capex: R$ 935 milhões | Dívida Líquida: R$ 1.096 milhões\n"
            + "\n".join(long_table_lines)
        )
        rel_slices = slice_release_pages([long_release_page], model_type="dcf_fcff")
        assert len(rel_slices) == 1
        assert "linhas omitidas" not in rel_slices[0].trecho
        assert "Linha Financeira 79" in rel_slices[0].trecho

        long_note_page = (
            "Nota 23. Provisões para processos judiciais e administrativos (contingências)\n"
            "Cível: 465.140 | Trabalhista: 187.191 | Tributária / Fiscal: 947.792\n"
            + "\n".join(long_table_lines)
        )
        note_slices = slice_itr_dfp_notes(["capa"] * 5 + [long_note_page])
        assert len(note_slices) == 1
        assert "linhas omitidas" not in note_slices[0].trecho
        assert "Linha Financeira 79" in note_slices[0].trecho

    def test_toc_and_glossary_filtered_while_sumario_executivo_kept(self):
        toc_page = (
            "Índice\n"
            "Análise Gerencial da Operação  03\n"
            "Sumário Executivo  05\n"
            "Carteira de Crédito  14\n"
            "Indicadores de Capital  23\n"
            "Glossário  31\n"
        )
        glossary_page = (
            "5. GLOSSÁRIO\n"
            "ROE = Lucro Líquido / Patrimônio Líquido Médio.\n"
            "Índice Combinado = (Sinistros + Despesas) / Prêmios Ganhos. Base 2026: 100%.\n"
        )
        exec_summary = (
            "Sumário Executivo\n"
            "Resultado Recorrente Gerencial: R$ 12,6 bilhões | ROE: 24,1% | Basileia: 15,4% | CET1: 12,7%\n"
            "Índice de Inadimplência (90 dias): 2,0% | Índice de Cobertura: 215%\n"
        )
        slices = slice_release_pages([toc_page, exec_summary, glossary_page], model_type="gordon_ddm")
        assert [s.pagina for s in slices] == [2]
        assert "24,1%" in slices[0].trecho

    def test_bilingual_pt_en_release_prioritizes_portuguese_pages(self):
        pt_p1 = (
            "Destaques Financeiros 3T26\n"
            "Receita Líquida atingiu R$ 7,1 bilhões no trimestre (+5,3%). "
            "Lucro Líquido e Patrimônio Líquido cresceram com variação positiva de 12,4%.\n"
            "Dívida Líquida de R$ 1,1 bilhão e investimentos (CapEx) de R$ 935 milhões."
        )
        pt_p2 = (
            "Resultado Operacional e Endividamento\n"
            "Ativos totais e despesas operacionais no trimestre apresentaram variação controlada.\n"
            "EBITDA ajustado de R$ 3,4 bilhões, margem EBITDA de 48,5% e FCOL de R$ 1,2 bilhão."
        )
        pt_p3 = (
            "Acionistas e Participações\n"
            "Lucro por ação e investimentos de 2026 sustentaram os proventos no trimestre.\n"
            "Dividendos e JCP anunciados somaram R$ 850 milhões com alavancagem de 1,2x."
        )
        en_p4 = (
            "Financial Highlights 3Q26\n"
            "Net revenue reached R$ 7.1 billion in the quarter (+5.3%). "
            "Net income and shareholders equity grew with operating highlights and assets expansion.\n"
            "Net debt of R$ 1.1 billion and CapEx investments of R$ 935 million."
        )
        en_p5 = (
            "Operating Earnings and Debt\n"
            "Total assets and operating expenses in the quarter showed positive change.\n"
            "Adjusted EBITDA of R$ 3.4 billion, EBITDA margin of 48.5% and free cash flow."
        )
        en_p6 = (
            "Shareholders and Equity\n"
            "Earnings per share and capital allocation supported dividends in the quarter.\n"
            "Total debt and interest expenses remained stable in 2026."
        )

        slices = slice_release_pages([pt_p1, pt_p2, pt_p3, en_p4, en_p5, en_p6], max_pages=6, model_type="dcf_fcff")
        pages_picked = [s.pagina for s in slices]
        assert pages_picked
        assert all(p <= 3 for p in pages_picked)

    def test_numeric_density_accepts_prose_metrics_and_diversity_rewards_new_topics(self):
        pages = [
            (
                "Desempenho Econômico-Financeiro 3T26\n"
                "EBITDA atingiu R$ 3,1 bilhões (+4,2%) e CapEx somou R$ 1,4 bilhão.\n"
                "Dívida Líquida encerrou o trimestre em R$ 33,4 bilhões (alavancagem 2,1x)."
            ),
            (
                "Desempenho Consolidado e Investimentos\n"
                "EBITDA ajustado de R$ 3,2 bilhões e investimentos de R$ 1,5 bilhão em 2026.\n"
                "Dívida Líquida estável em R$ 33,4 bilhões."
            ),
            (
                "1.2) Endividamento e Derivativos\n"
                "Cerca de R$ 8,5 bilhões em dívida possuem hedge e swap cambial (22,16% do total).\n"
                "Considera principal, juros, derivativos e os mútuos com a SGEL."
            ),
        ]
        slices = slice_release_pages(pages, max_pages=2, model_type="dcf_fcff")
        picked = [s.pagina for s in slices]
        assert 3 in picked

    def test_model_aware_scoring_and_char_budget(self):
        bank_page = (
            "Indicadores Bancários 3T26\n"
            "ROE recorrente de 22,5% e ROAE de 21,8%, com Basileia de 15,4% e CET1 de 12,7%.\n"
            "Inadimplência (NPL 90d) em 2,0%, índice de cobertura de 215% e PCLD controlada."
        )
        infra_page = (
            "Indicadores Operacionais de Concessão 3T26\n"
            "EBITDA-AL de R$ 2.800 milhões, CapEx de R$ 900 milhões, FCOL de R$ 1.200 milhões.\n"
            "Base de remuneração (RAB) e revisão tarifária da concessão em 2026."
        )
        bank_pick = slice_release_pages([infra_page, bank_page], max_pages=1, model_type="gordon_ddm")
        infra_pick = slice_release_pages([infra_page, bank_page], max_pages=1, model_type="dcf_fcff")
        assert [s.pagina for s in bank_pick] == [2]
        assert [s.pagina for s in infra_pick] == [1]

        # Budget test across large pages
        pad = "\n" + ("Detalhamento operacional 2026: R$ 1.234,56 milhões (+5,0%). " * 3)
        big_pages = [
            f"Página {i} EBITDA-AL R$ {1000+i} milhões CapEx R$ {200+i} milhões" + (pad * 35)
            for i in range(1, 9)
        ]
        budgeted = slice_release_pages(big_pages, max_pages=8, model_type="dcf_fcff", max_chars=12000)
        assert 1 <= len(budgeted) < 8
        assert sum(len(s.trecho) for s in budgeted) <= 12000

    def test_format_full_page_text_collapses_horizontal_spaces(self):
        raw = "Receita Líquida          7.069          6.711          5,3%   \n\n\n\nCapEx          978\n"
        formatted = format_full_page_text(raw)
        assert formatted == "Receita Líquida  7.069  6.711  5,3%\n\nCapEx  978"


class TestFindAndSliceCompanyPdfs:
    def test_find_company_pdfs_disambiguates_itub_vs_itsa_and_classifies_kinds(self, tmp_path: Path):
        (tmp_path / "ITUB4_Release_2T26.pdf").write_bytes(b"%PDF-1.4 dummy release")
        (tmp_path / "ITSA4_ITR_2T26.pdf").write_bytes(b"%PDF-1.4 dummy itsa")
        (tmp_path / "Itau_Unibanco_DFP_2025.pdf").write_bytes(b"%PDF-1.4 dummy dfp")
        (tmp_path / "Itausa_Apresentacao_Institucional.pdf").write_bytes(b"%PDF-1.4 dummy")

        itub_docs = find_company_pdfs("ITUB4", denom_cia="ITAU UNIBANCO HOLDING S.A.", reports_dir=tmp_path)
        itub_names = [d["filename"] for d in itub_docs]
        assert itub_names == ["ITUB4_Release_2T26.pdf", "Itau_Unibanco_DFP_2025.pdf"]
        assert itub_docs[0]["doc_kind"] == "RELEASE"
        assert itub_docs[1]["doc_kind"] == "DFP"

        itsa_docs = find_company_pdfs("ITSA4", denom_cia="ITAÚSA S.A.", reports_dir=tmp_path)
        assert [d["filename"] for d in itsa_docs] == [
            "Itausa_Apresentacao_Institucional.pdf",
            "ITSA4_ITR_2T26.pdf",
        ]
        assert itsa_docs[0]["doc_kind"] == "RELEASE"
        assert itsa_docs[1]["doc_kind"] == "ITR"

    def test_find_company_pdfs_disambiguates_bbas_bbse_and_cxse(self, tmp_path: Path):
        (tmp_path / "Release de Resultados 3T26 BB Seguridade.pdf").write_bytes(b"%PDF-1.4")
        (tmp_path / "Release de Resultados 3T26 Caixa Seguridade.pdf").write_bytes(b"%PDF-1.4")
        (tmp_path / "Banco_do_Brasil_Release_3T26.pdf").write_bytes(b"%PDF-1.4")

        bbse_docs = find_company_pdfs("BBSE3", denom_cia="BB SEGURIDADE PARTICIPAÇÕES S.A.", reports_dir=tmp_path)
        cxse_docs = find_company_pdfs("CXSE3", denom_cia="CAIXA SEGURIDADE PARTICIPAÇÕES S.A.", reports_dir=tmp_path)
        bbas_docs = find_company_pdfs("BBAS3", denom_cia="BCO BRASIL S.A.", reports_dir=tmp_path)

        assert [d["filename"] for d in bbse_docs] == ["Release de Resultados 3T26 BB Seguridade.pdf"]
        assert [d["filename"] for d in cxse_docs] == ["Release de Resultados 3T26 Caixa Seguridade.pdf"]
        assert [d["filename"] for d in bbas_docs] == ["Banco_do_Brasil_Release_3T26.pdf"]

    def test_extract_pdf_pages_with_pymupdf_preserves_tables_and_collapses_whitespace(self, tmp_path: Path):
        pdf_path = tmp_path / "sample_release.pdf"
        doc = pymupdf.open()
        p1 = doc.new_page()
        p1.insert_text((50, 80), "Indicador", fontsize=11)
        p1.insert_text((420, 80), "3T26", fontsize=11)
        p1.insert_text((50, 100), "Receita Liquida", fontsize=11)
        p1.insert_text((420, 100), "7.069", fontsize=11)
        p2 = doc.new_page()
        p2.insert_text((50, 80), "Basileia", fontsize=11)
        p2.insert_text((420, 80), "15,4%", fontsize=11)
        doc.save(pdf_path)
        doc.close()

        pages = extract_pdf_pages(pdf_path)
        assert len(pages) == 2
        assert "Indicador  3T26" in pages[0]
        assert "Receita Liquida  7.069" in pages[0]
        assert "   " not in pages[0]
        assert "Basileia  15,4%" in pages[1]

    def test_slice_company_pdfs_returns_pdf_dossier_model(self, tmp_path: Path, monkeypatch):
        rel_pdf = tmp_path / "TIMS3_Release_2T26.pdf"
        rel_pdf.write_bytes(b"%PDF-1.4 dummy")

        fake_pages = [
            "Sumário executivo",
            (
                "Destaques 2T26\n"
                "Receita Líquida: 6.965,00 | 6.600,00 | +5,5%\n"
                "EBITDA-AL: 2.802,00 | 2.600,00 | +7,8%\n"
                "Capex: 935,00 | 882,00 | +6,0%\n"
                "Dívida Líquida: 1.096,00 | Alavancagem: -0,10x\n"
            ),
        ]
        monkeypatch.setattr(pdf_slicer, "extract_pdf_pages", lambda _path: fake_pages)

        dossier = slice_company_pdfs("TIMS3", denom_cia="TIM S.A.", reports_dir=tmp_path)
        assert isinstance(dossier, PdfDossier)
        assert dossier.ticker == "TIMS3"
        assert dossier.matched_pdfs_count == 1
        assert dossier.documents[0].doc_kind == "RELEASE"
        assert dossier.documents[0].total_pages == 2
        assert dossier.documents[0].sliced_pages_count == 1
        assert dossier.documents[0].slices[0].pagina == 2
