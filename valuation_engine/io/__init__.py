"""Camada de I/O, exportação JSON canônica e formatação de dossiês em Modo Cego."""

from valuation_engine.io.dossier_markdown import (
    format_blind_dossier,
    format_cvm_markdown,
    format_pdf_slices_markdown,
    format_validation_report,
)
from valuation_engine.io.export import load_valuation_json, save_valuation_json

__all__ = [
    "save_valuation_json",
    "load_valuation_json",
    "format_blind_dossier",
    "format_validation_report",
    "format_cvm_markdown",
    "format_pdf_slices_markdown",
]
