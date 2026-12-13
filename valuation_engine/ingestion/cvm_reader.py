"""Leitura determinística de CSVs dentro dos arquivos ZIP da CVM (DFP e ITR)."""

import csv
import io
import re
import unicodedata
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from valuation_engine.registry.companies import lookup_company, normalize_ticker_prefix


def norm_text(text: str) -> str:
    """Normaliza texto para minúsculas sem acentos para matching resiliente de contas CVM."""
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(ch)
    ).lower()


def scale_divisor(escala: str) -> float:
    """Retorna o divisor para converter `VL_CONTA` em R$ Milhões."""
    return 1_000_000.0 if (escala or "").strip().upper() in ("UNIDADE", "UNIDADES", "REAL", "REAIS") else 1000.0


def safe_float(val: Any) -> float:
    """Converte valor textual de CSV para float com fallback seguro para 0.0."""
    if val is None or val == "":
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def _read_zip_csv(
    zf: zipfile.ZipFile, filename: str, predicate: Callable[[dict[str, str]], bool] | None = None
) -> list[dict[str, str]]:
    with zf.open(filename) as f:
        reader = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")
        return [row for row in reader if predicate(row)] if predicate else list(reader)


def _find_company_in_zip(
    zp: Path, target_cd_cvm: str | None, tokens: list[str]
) -> tuple[str, str, str] | None:
    """Procura `(cd_cvm, cnpj_cia, denom_cia)` na tabela cadastral de um ZIP CVM."""
    try:
        with zipfile.ZipFile(zp) as zf:
            meta = [n for n in zf.namelist() if re.match(r"^(dfp|itr)_cia_aberta_\d{4}\.csv$", n)]
            if not meta:
                return None
            rows = _read_zip_csv(zf, meta[0])
    except zipfile.BadZipFile:
        return None

    if target_cd_cvm:
        for r in rows:
            if r.get("CD_CVM", "").zfill(6) == target_cd_cvm:
                return (r["CD_CVM"].zfill(6), r.get("CNPJ_CIA", ""), r.get("DENOM_CIA", ""))
    for r in rows:
        denom = f"{r.get('DENOM_CIA', '')} {r.get('DENOM_COMERC', '')}".upper()
        if tokens and all(tok in denom for tok in tokens):
            return (r["CD_CVM"].zfill(6), r.get("CNPJ_CIA", ""), r.get("DENOM_CIA", ""))
    return None


def resolve_cvm_company(
    ticker: str,
    zip_paths: list[Path],
    empresa_hint: str = "",
) -> tuple[str | None, str | None, str | None]:
    """Resolve `(cd_cvm, cnpj_cia, denom_cia)` a partir do ticker ou nome nos CSVs da CVM."""
    prefix = normalize_ticker_prefix(ticker)
    profile = lookup_company(ticker)
    target_cd_cvm = profile.cd_cvm.zfill(6) if profile is not None else None
    search_hint = empresa_hint.strip().upper() or (profile.denom_cia.upper() if profile else "")
    tokens = [
        t for t in re.split(r"\s+", search_hint or prefix) if len(t) >= 3 and t not in ("S.A.", "S/A")
    ] or ([prefix] if prefix else [])

    for zp in zip_paths:
        if zp and zp.exists():
            if found := _find_company_in_zip(zp, target_cd_cvm, tokens):
                return found

    return (target_cd_cvm, None, search_hint) if target_cd_cvm else (None, None, None)


def read_capital_rows(
    zp: Path | None,
    cnpj_cia: str,
    trimestre_itr: int | None = None,
) -> dict[str, str] | None:
    """Lê a linha mais recente (ou do trimestre especificado) de `composicao_capital`."""
    if not zp or not zp.exists() or not cnpj_cia:
        return None
    with zipfile.ZipFile(zp) as zf:
        cap_files = [n for n in zf.namelist() if "composicao_capital" in n]
        if not cap_files:
            return None
        matching = _read_zip_csv(zf, cap_files[0], lambda r: r.get("CNPJ_CIA") == cnpj_cia)
        if not matching:
            return None
        if trimestre_itr is not None:
            month_str = f"-{trimestre_itr * 3:02d}-"
            matching = [r for r in matching if month_str in r.get("DT_REFER", "")] or matching
        return max(matching, key=lambda r: (r.get("DT_REFER", ""), int(r.get("VERSAO", "1") or 1)))


def read_statement_rows(
    zp: Path | None,
    doc_prefix: str,
    stmt: str,
    year: int,
    cd_cvm: str,
    ordem_exerc: str = "ÚLTIMO",
    dt_refer_filter: str | None = None,
    preferred_scopes: tuple[str, ...] = ("con", "ind"),
) -> tuple[str, list[dict[str, str]]]:
    """Lê as linhas de uma demonstração (`BPA`, `BPP`, `DRE`, `DFC_MI`, `DFC_MD`),
    priorizando `preferred_scopes` (padrão: `con` e fallback `ind`)
    caso `con` não possua linhas não-zeradas para aquele período.
    """
    if not zp or not zp.exists():
        return ("", [])
    target_cvm = cd_cvm.zfill(6)
    with zipfile.ZipFile(zp) as zf:
        names = set(zf.namelist())
        for scope in preferred_scopes:
            fname = f"{doc_prefix}_cia_aberta_{stmt}_{scope}_{year}.csv"
            if fname not in names:
                continue
            rows = _read_zip_csv(
                zf,
                fname,
                lambda r: (
                    r.get("CD_CVM", "").zfill(6) == target_cvm
                    and r.get("ORDEM_EXERC", "") == ordem_exerc
                    and (not dt_refer_filter or r.get("DT_REFER", "") == dt_refer_filter)
                ),
            )
            if not rows:
                continue
            latest_dt = max(r.get("DT_REFER", "") for r in rows)
            dt_rows = [r for r in rows if r.get("DT_REFER", "") == latest_dt]
            max_ver = max(int(r.get("VERSAO", "1") or 1) for r in dt_rows)
            latest_rows = [r for r in dt_rows if int(r.get("VERSAO", "1") or 1) == max_ver]
            if any(abs(safe_float(r.get("VL_CONTA"))) > 1e-6 for r in latest_rows):
                return (scope, latest_rows)
    return ("", [])
