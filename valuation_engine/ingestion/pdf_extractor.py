"""Localização de PDFs em `reports/` e extração limpa de texto por página via `pymupdf`."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pymupdf

from valuation_engine.registry.companies import get_pdf_aliases, normalize_ticker_prefix

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "reports"

_MULTI_SPACE_RE = re.compile(r" {3,}")
_MULTI_SEP_RE = re.compile(r"\s+")


def _collapse_layout_whitespace(text: str) -> str:
    """Colapsa sequências horizontais longas de espaços preservando quebras de linha."""
    return "\n".join(_MULTI_SPACE_RE.sub("  ", ln.rstrip()) for ln in text.splitlines())


def _extract_pymupdf_page(page: pymupdf.Page) -> str:
    """Reconstrói linhas ordenadas por coordenada vertical preservando colunas sem inflar espaços."""
    words = page.get_text("words", sort=False)
    if not words:
        return _collapse_layout_whitespace(page.get_text("text", sort=True))

    items = [
        ((w[1] + w[3]) * 0.5, w[0], w[2], w[3] - w[1], w[4])
        for w in words
        if w[4].strip()
    ]
    if not items:
        return ""

    items.sort(key=lambda t: (t[0], t[1]))
    lines: list[list[tuple[float, float, str]]] = []
    cur_y = items[0][0]
    cur_h = items[0][3]
    cur_row: list[tuple[float, float, str]] = []

    for yc, x0, x1, h, txt in items:
        tol = max(1.8, min(min(cur_h, h) * 0.45, 3.0))
        if abs(yc - cur_y) <= tol:
            cur_row.append((x0, x1, txt))
        else:
            cur_row.sort(key=lambda t: t[0])
            lines.append(cur_row)
            cur_row = [(x0, x1, txt)]
            cur_y = yc
            cur_h = h

    if cur_row:
        cur_row.sort(key=lambda t: t[0])
        lines.append(cur_row)

    out_lines: list[str] = []
    for row in lines:
        parts: list[str] = []
        prev_x1: float | None = None
        for x0, x1, txt in row:
            if prev_x1 is not None:
                parts.append("  " if (x0 - prev_x1) > 10.0 else " ")
            parts.append(txt)
            prev_x1 = x1
        out_lines.append("".join(parts).rstrip())

    return "\n".join(out_lines)


def _match_alias_in_filename(alias: str, fname_low: str) -> bool:
    """Verifica correspondência exata do alias no nome do arquivo sem colisões parciais."""
    if alias.endswith(" ") or alias.endswith("-") or alias.endswith("."):
        stripped = alias.strip()
        return (
            alias in fname_low
            or fname_low.startswith(stripped)
            or fname_low.endswith(stripped + ".pdf")
        )

    if " " in alias.strip():
        parts = [re.escape(tok) for tok in _MULTI_SEP_RE.split(alias.strip()) if tok]
        body = r"[\s_\-\.]+".join(parts)
    else:
        body = re.escape(alias)
    pattern = rf"(^|[^a-z0-9]){body}([^a-z0-9]|$)"
    return bool(re.search(pattern, fname_low))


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

        is_match = any(_match_alias_in_filename(al, fname_low) for al in aliases)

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


def _extract_with_pdftotext(pdf_path: Path) -> list[str]:
    """Fallback de extração via `pdftotext -layout` caso `pymupdf` falhe."""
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
        pages = [_collapse_layout_whitespace(p) for p in proc.stdout.split("\x0c")]
        if pages and not pages[-1].strip():
            pages.pop()
        return pages
    except (subprocess.SubprocessError, OSError):
        return []


def extract_pdf_pages(pdf_path: Path) -> list[str]:
    """Extrai o texto limpo de todas as páginas do PDF via `pymupdf` (fallback para `pdftotext`)."""
    if not pdf_path.exists():
        return []

    try:
        with pymupdf.open(pdf_path) as doc:
            return [_extract_pymupdf_page(page) for page in doc]
    except Exception:
        return _extract_with_pdftotext(pdf_path)
