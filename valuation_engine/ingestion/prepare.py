"""Orquestração da Fase 1 (preparação unificada de dossiê CVM + PDFs locais)."""

from pathlib import Path

from valuation_engine.ingestion.cvm_client import DEFAULT_CACHE_DIR
from valuation_engine.ingestion.cvm_pipeline import fetch_cvm_accounting_data
from valuation_engine.ingestion.pdf_extractor import DEFAULT_REPORTS_DIR
from valuation_engine.ingestion.pdf_slicer import slice_company_pdfs
from valuation_engine.schemas.ingestion import PdfDossier, PreparedDossier


def prepare_company_dossier(
    ticker: str,
    ano_dfp: int | None = None,
    ano_itr: int | None = None,
    trimestre_itr: int | None = None,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
    include_pdfs: bool = True,
    reference_year: int | None = None,
) -> PreparedDossier:
    """Prepara o dossiê completo (`CvmAccountingDossier` + `PdfDossier` opcional) para o `ticker`."""
    cvm_dossier = fetch_cvm_accounting_data(
        ticker=ticker,
        ano_dfp=ano_dfp,
        ano_itr=ano_itr,
        trimestre_itr=trimestre_itr,
        cache_dir=cache_dir,
        reference_year=reference_year,
    )

    pdfs: PdfDossier | None = None
    if include_pdfs:
        pdfs = slice_company_pdfs(
            ticker=ticker,
            denom_cia=cvm_dossier.denom_cia or "",
            reports_dir=reports_dir,
        )

    return PreparedDossier(
        ticker=cvm_dossier.ticker,
        cvm=cvm_dossier,
        pdfs_locais=pdfs,
    )
