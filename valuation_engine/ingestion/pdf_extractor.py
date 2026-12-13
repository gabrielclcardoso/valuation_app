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
_DOC_KIND_ORDER = {"RELEASE": 0, "ITR": 1, "DFP": 2, "OUTRO": 3}
_DOC_KIND_PATTERNS = (
    ("RELEASE", re.compile(r"release|resultado|earnings|apresenta")),
    ("ITR", re.compile(r"itr|[123]t\d{2}")),
    ("DFP", re.compile(r"dfp|12-31|4t\d{2}")),
)


def normalize_page_lines(
    text: str,
    *,
    collapse_spaces: bool = True,
    collapse_blanks: bool = True,
) -> list[str]:
    """Normaliza espaços horizontais e opcionalmente colapsa linhas em branco consecutivas."""
    cleaned: list[str] = []
    for ln in text.splitlines():
        norm = (_MULTI_SPACE_RE.sub("  ", ln) if collapse_spaces else ln).rstrip()
        if not collapse_blanks or norm.strip():
            cleaned.append(norm)
        elif cleaned and cleaned[-1] != "":
            cleaned.append("")
    while collapse_blanks and cleaned and not cleaned[-1]:
        cleaned.pop()
    return cleaned


def _extract_pymupdf_page(page: pymupdf.Page) -> str:
    """Reconstrói linhas ordenadas por coordenada vertical preservando colunas sem inflar espaços."""
    words = page.get_text("words", sort=False)
    items = sorted(((w[1] + w[3]) * 0.5, w[0], w[2], w[3] - w[1], w[4]) for w in words if w[4].strip())
    if not items:
        return "" if words else "\n".join(normalize_page_lines(page.get_text("text", sort=True), collapse_blanks=False))

    rows: list[list[tuple[float, float, str]]] = []
    cur_y, cur_h = items[0][0], items[0][3]
    for yc, x0, x1, h, txt in items:
        if not rows or abs(yc - cur_y) > max(1.8, min(min(cur_h, h) * 0.45, 3.0)):
            rows.append([])
            cur_y, cur_h = yc, h
        rows[-1].append((x0, x1, txt))

    out_lines: list[str] = []
    for row in rows:
        row.sort()
        parts = [row[0][2]] + [("  " if (x0 - row[i][1]) > 10.0 else " ") + txt for i, (x0, _, txt) in enumerate(row[1:])]
        out_lines.append("".join(parts).rstrip())
    return "\n".join(out_lines)


def _match_alias_in_filename(alias: str, fname_low: str) -> bool:
    """Verifica correspondência exata do alias no nome do arquivo sem colisões parciais."""
    stripped = alias.strip()
    if not stripped:
        return False
    tokens = _MULTI_SEP_RE.split(stripped)
    body = r"[\s_\-\.]+".join(re.escape(tok) for tok in tokens if tok)
    return bool(re.search(rf"(^|[^a-z0-9]){body}([^a-z0-9]|$)", fname_low))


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
    matched: list[dict[str, Any]] = []

    for pdf_path in sorted(reports_dir.glob("*.pdf")):
        fname_low = pdf_path.name.lower()
        # Evitar confundir "itau" com "itausa"
        if prefix == "ITUB" and any(k in fname_low for k in ("itausa", "itaúsa", "itsa")):
            continue
        if not any(_match_alias_in_filename(al, fname_low) for al in aliases):
            continue
        doc_kind = next((kind for kind, pat in _DOC_KIND_PATTERNS if pat.search(fname_low)), "OUTRO")
        matched.append(
            {
                "path": pdf_path,
                "filename": pdf_path.name,
                "doc_kind": doc_kind,
                "size_kb": round(pdf_path.stat().st_size / 1024.0, 1),
            }
        )

    matched.sort(key=lambda x: (_DOC_KIND_ORDER.get(x["doc_kind"], 9), x["filename"]))
    return matched


def _extract_with_pdftotext(pdf_path: Path) -> list[str]:
    """Fallback de extração via `pdftotext -layout` caso `pymupdf` falhe."""
    bin_path = shutil.which("pdftotext")
    if not bin_path:
        return []
    try:
        proc = subprocess.run(
            [bin_path, "-layout", str(pdf_path), "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return []
    if proc.returncode != 0 or not proc.stdout:
        return []
    pages = ["\n".join(normalize_page_lines(p, collapse_blanks=False)) for p in proc.stdout.split("\x0c")]
    return pages[:-1] if pages and not pages[-1].strip() else pages


def extract_pdf_pages(pdf_path: Path) -> list[str]:
    """Extrai o texto limpo de todas as páginas do PDF via `pymupdf` (fallback para `pdftotext`)."""
    if not pdf_path.exists():
        return []
    try:
        with pymupdf.open(pdf_path) as doc:
            return [_extract_pymupdf_page(page) for page in doc]
    except Exception:
        return _extract_with_pdftotext(pdf_path)
