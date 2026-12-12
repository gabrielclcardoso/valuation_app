"""Camada desacoplada de ingestão contábil (CVM DFP/ITR) e fatiamento cirúrgico de PDFs."""

from valuation_engine.ingestion.cvm_client import (
    CVM_BASE_URL,
    DEFAULT_CACHE_DIR,
    ensure_cvm_zip,
)
from valuation_engine.ingestion.cvm_parsers import (
    parse_balance_sheet,
    parse_capital_structure,
    parse_dre_and_dfc,
)
from valuation_engine.ingestion.cvm_pipeline import fetch_cvm_accounting_data
from valuation_engine.ingestion.cvm_reader import (
    read_capital_rows,
    read_statement_rows,
    resolve_cvm_company,
    safe_float,
    scale_divisor,
)
from valuation_engine.ingestion.pdf_extractor import (
    DEFAULT_REPORTS_DIR,
    extract_pdf_pages,
    find_company_pdfs,
)
from valuation_engine.ingestion.pdf_slicer import (
    clean_page_excerpt,
    slice_company_pdfs,
    slice_itr_dfp_notes,
    slice_release_pages,
)
from valuation_engine.ingestion.prepare import prepare_company_dossier

__all__ = [
    "CVM_BASE_URL",
    "DEFAULT_CACHE_DIR",
    "DEFAULT_REPORTS_DIR",
    "ensure_cvm_zip",
    "scale_divisor",
    "safe_float",
    "resolve_cvm_company",
    "read_capital_rows",
    "read_statement_rows",
    "parse_capital_structure",
    "parse_balance_sheet",
    "parse_dre_and_dfc",
    "fetch_cvm_accounting_data",
    "find_company_pdfs",
    "extract_pdf_pages",
    "clean_page_excerpt",
    "slice_release_pages",
    "slice_itr_dfp_notes",
    "slice_company_pdfs",
    "prepare_company_dossier",
]
