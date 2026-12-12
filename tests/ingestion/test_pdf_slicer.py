"""Testes unitários e de integração para o fatiador cirúrgico de PDFs."""

from pathlib import Path

from valuation_engine.ingestion import pdf_slicer
from valuation_engine.ingestion.pdf_extractor import find_company_pdfs
from valuation_engine.ingestion.pdf_slicer import (
    clean_page_excerpt,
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
