"""Localização de PDFs em `reports/` e extração de texto por página via `pdftotext`."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from valuation_engine.registry.companies import get_pdf_aliases, normalize_ticker_prefix

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "reports"


def find_company_pdfs(
    ticker: str,
    denom_cia: str = "",
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> list[dict[str, Any]]:
    """Localiza todos os PDFs em `reports/` pertencentes ao `ticker` e classifica-os
    em `RELEASE`, `ITR`, `DFP` ou `OUTRO`.
    """
    if not reports_dir.exists():
        return []

    prefix = normalize_ticker_prefix(ticker)
    aliases = get_pdf_aliases(ticker, denom_cia=denom_cia)

    matched_files: list[dict[str, Any]] = []
    for pdf_path in sorted(reports_dir.glob("*.pdf")):
        fname_low = pdf_path.name.lower()
        # Evitar confundir "itau" com "itausa"
        if prefix == "ITUB" and ("itausa" in fname_low or "itaúsa" in fname_low or "itsa" in fname_low):
            continue

        is_match = False
        for al in aliases:
            if al.endswith(" ") or al.endswith("-") or al.endswith("."):
                if (
                    al in fname_low
                    or fname_low.startswith(al.strip())
                    or fname_low.endswith(al.strip() + ".pdf")
                ):
                    is_match = True
                    break
            else:
                pattern = rf"(^|[^a-z0-9]){re.escape(al)}([^a-z0-9]|$)"
                if re.search(pattern, fname_low):
                    is_match = True
                    break

        if not is_match:
            continue

        doc_kind = "OUTRO"
        if any(k in fname_low for k in ("release", "resultado", "earnings", "apresenta")):
            doc_kind = "RELEASE"
        elif "itr" in fname_low or re.search(r"[123]t\d{2}", fname_low):
            doc_kind = "ITR"
        elif "dfp" in fname_low or "12-31" in fname_low or re.search(r"4t\d{2}", fname_low):
            doc_kind = "DFP"

        matched_files.append(
            {
                "path": pdf_path,
                "filename": pdf_path.name,
                "doc_kind": doc_kind,
                "size_kb": round(pdf_path.stat().st_size / 1024.0, 1),
            }
        )

    order_map = {"RELEASE": 0, "ITR": 1, "DFP": 2, "OUTRO": 3}
    matched_files.sort(key=lambda x: (order_map.get(x["doc_kind"], 9), x["filename"]))
    return matched_files


def extract_pdf_pages(pdf_path: Path) -> list[str]:
    """Extrai o texto de todas as páginas do PDF em uma única chamada rápida ao `pdftotext -layout`."""
    if not pdf_path.exists():
        return []
    pdftotext_bin = shutil.which("pdftotext")
    if not pdftotext_bin:
        return []

    try:
        proc = subprocess.run(
            [pdftotext_bin, "-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return []
        pages = proc.stdout.split("\x0c")
        if pages and not pages[-1].strip():
            pages.pop()
        return pages
    except (subprocess.SubprocessError, OSError):
        return []
