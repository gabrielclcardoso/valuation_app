"""Leitura determinística de CSVs dentro dos arquivos ZIP da CVM (DFP e ITR)."""

import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Any

from valuation_engine.registry.companies import lookup_company, normalize_ticker_prefix


def scale_divisor(escala: str) -> float:
    """Retorna o divisor para converter `VL_CONTA` em R$ Milhões."""
    esc = (escala or "").strip().upper()
    if esc == "MIL":
        return 1000.0
    if esc in ("UNIDADE", "UNIDADES", "REAL", "REAIS"):
        return 1_000_000.0
    return 1000.0


def safe_float(val: Any) -> float:
    """Converte valor textual de CSV para float com fallback seguro para 0.0."""
    try:
        if val is None or val == "":
            return 0.0
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def resolve_cvm_company(
    ticker: str,
    zip_paths: list[Path],
    empresa_hint: str = "",
) -> tuple[str | None, str | None, str | None]:
    """Resolve `(cd_cvm, cnpj_cia, denom_cia)` a partir do ticker ou nome nos CSVs da CVM."""
    prefix = normalize_ticker_prefix(ticker)
    profile = lookup_company(ticker)

    target_cd_cvm: str | None = None
    search_hint = empresa_hint.strip().upper()

    if profile is not None:
        target_cd_cvm = profile.cd_cvm
        if not search_hint:
            search_hint = profile.denom_cia.upper()

    for zp in zip_paths:
        if not zp or not zp.exists():
            continue
        try:
            with zipfile.ZipFile(zp) as zf:
                meta_files = [
                    n
                    for n in zf.namelist()
                    if re.match(r"^(dfp|itr)_cia_aberta_\d{4}\.csv$", n)
                ]
                if not meta_files:
                    continue
                with zf.open(meta_files[0]) as f:
                    reader = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")
                    rows = list(reader)
                    if target_cd_cvm:
                        for r in rows:
                            if r.get("CD_CVM", "").zfill(6) == target_cd_cvm.zfill(6):
                                return (
                                    r["CD_CVM"].zfill(6),
                                    r.get("CNPJ_CIA", ""),
                                    r.get("DENOM_CIA", ""),
                                )

                    tokens = [
                        t
                        for t in re.split(r"\s+", search_hint or prefix)
                        if len(t) >= 3 and t not in ("S.A.", "S/A")
                    ]
                    if not tokens and prefix:
                        tokens = [prefix]
                    for r in rows:
                        denom = (
                            r.get("DENOM_CIA", "") + " " + r.get("DENOM_COMERC", "")
                        ).upper()
                        if tokens and all(tok in denom for tok in tokens):
                            return (
                                r["CD_CVM"].zfill(6),
                                r.get("CNPJ_CIA", ""),
                                r.get("DENOM_CIA", ""),
                            )
        except zipfile.BadZipFile:
            continue

    if target_cd_cvm:
        return target_cd_cvm.zfill(6), None, search_hint
    return None, None, None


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
        with zf.open(cap_files[0]) as f:
            reader = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")
            matching = [r for r in reader if r.get("CNPJ_CIA") == cnpj_cia]
            if not matching:
                return None

            if trimestre_itr is not None:
                month_str = f"-{trimestre_itr * 3:02d}-"
                filtered = [r for r in matching if month_str in r.get("DT_REFER", "")]
                if filtered:
                    matching = filtered

            matching.sort(
                key=lambda r: (r.get("DT_REFER", ""), int(r.get("VERSAO", "1") or 1)),
                reverse=True,
            )
            return matching[0]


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
        for scope in preferred_scopes:
            fname = f"{doc_prefix}_cia_aberta_{stmt}_{scope}_{year}.csv"
            if fname not in zf.namelist():
                continue
            with zf.open(fname) as f:
                reader = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")
                rows = [
                    r
                    for r in reader
                    if r.get("CD_CVM", "").zfill(6) == target_cvm
                    and r.get("ORDEM_EXERC", "") == ordem_exerc
                ]
                if dt_refer_filter:
                    rows = [r for r in rows if r.get("DT_REFER", "") == dt_refer_filter]

                if not rows:
                    continue

                latest_dt = max(r.get("DT_REFER", "") for r in rows)
                rows = [r for r in rows if r.get("DT_REFER", "") == latest_dt]
                max_ver = max(int(r.get("VERSAO", "1") or 1) for r in rows)
                rows = [r for r in rows if int(r.get("VERSAO", "1") or 1) == max_ver]

                non_zero = [r for r in rows if abs(safe_float(r.get("VL_CONTA"))) > 1e-6]
                if non_zero:
                    return (scope, rows)
    return ("", [])
