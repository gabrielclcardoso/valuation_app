"""Pipeline orquestrador da ingestão contábil CVM (DFP + ITR) em `CvmAccountingDossier`."""

import datetime
from pathlib import Path

from valuation_engine.ingestion.cvm_client import DEFAULT_CACHE_DIR, ensure_cvm_zip
from valuation_engine.ingestion.cvm_parsers import (
    parse_balance_sheet,
    parse_capital_structure,
    parse_dre_and_dfc,
)
from valuation_engine.ingestion.cvm_reader import (
    norm_text,
    read_capital_rows,
    read_statement_rows,
    resolve_cvm_company,
    safe_float,
    scale_divisor,
)
from valuation_engine.schemas.ingestion import (
    BalanceSheetSnapshot,
    CvmAccountingDossier,
    DCFHistoricalSummary,
    IndividualHoldingSnapshot,
    PeriodFinancials,
)
from valuation_engine.steps.growth import calculate_cagr


def _series_cagr_or_none(vals: list[float]) -> float | None:
    if len(vals) >= 2 and vals[0] > 0 and vals[-1] > 0:
        return calculate_cagr(vals[0], vals[-1], len(vals) - 1)
    return None


def _has_related_party_debt_in_dfc(dfc_rows: list[dict[str, str]]) -> bool:
    """Detecta se a DFC (6.03.*) evidencia captações/amortizações de mútuos com partes relacionadas."""
    for r in dfc_rows:
        if not r.get("CD_CONTA", "").startswith("6.03.") or abs(safe_float(r.get("VL_CONTA"))) <= 1e-6:
            continue
        ds = norm_text(r.get("DS_CONTA", ""))
        if "mutuo" in ds or (
            "partes relacionadas" in ds
            and any(k in ds for k in ("emprestim", "financiament", "captac", "amortiz"))
        ):
            return True
    return False


def _read_pl_controlador_ref(
    zp: Path | None, year: int, cd_cvm: str, ordem_exerc: str, num_acoes: float
) -> float:
    """Lê apenas o BPP de um exercício comparativo para extrair `patrimonio_liquido_controlador_mi`."""
    if not zp:
        return 0.0
    sc_bpp, bpp_rows = read_statement_rows(zp, "dfp", "BPP", year, cd_cvm, ordem_exerc)
    bp = parse_balance_sheet([], bpp_rows, sc_bpp, num_acoes) if bpp_rows else None
    return bp.patrimonio_liquido_controlador_mi if bp else 0.0


def _extract_parent_ga_mi(dre_ind_rows: list[dict[str, str]]) -> float:
    """Extrai Despesas Gerais e Administrativas anuais da controladora (`3.04`, `3.04.*` ou `3.05.*`)."""
    if not dre_ind_rows:
        return 0.0
    div_d = scale_divisor(dre_ind_rows[0].get("ESCALA_MOEDA", "MIL"))
    non_zero = sorted(
        (
            (r.get("CD_CONTA", ""), norm_text(r.get("DS_CONTA", "")), abs(safe_float(r.get("VL_CONTA")) / div_d))
            for r in dre_ind_rows
            if abs(safe_float(r.get("VL_CONTA")) / div_d) > 1e-6
        ),
        key=lambda x: (len(x[0]), x[0]),
    )
    predicates = (
        lambda cd, ds: ("gerais e administrativas" in ds and "outras" not in ds) or (cd == "3.04" and "administrativas" in ds),
        lambda cd, ds: cd.startswith(("3.04.", "3.05.")) and "gerais e administrativas" in ds,
        lambda cd, ds: cd.startswith(("3.04.", "3.05.")) and "administrativas" in ds and "outras" not in ds,
        lambda cd, ds: cd.startswith(("3.04.", "3.05.")) and "administrativas" in ds,
        lambda cd, _: cd == "3.04.02",
    )
    for pred in predicates:
        for cd, ds, val_mi in non_zero:
            if pred(cd, ds):
                return val_mi
    return 0.0


def _read_bp_pair(
    zp: Path | None, doc_prefix: str, year: int, cd_cvm: str,
    *, dt_refer_filter: str | None = None, preferred_scopes: tuple[str, ...] = ("con", "ind"),
) -> tuple[str, list[dict[str, str]], list[dict[str, str]]]:
    sc_bpa, bpa = read_statement_rows(
        zp, doc_prefix, "BPA", year, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_refer_filter, preferred_scopes=preferred_scopes
    )
    sc_bpp, bpp = read_statement_rows(
        zp, doc_prefix, "BPP", year, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_refer_filter, preferred_scopes=preferred_scopes
    )
    return sc_bpa or sc_bpp, bpa, bpp


def _load_dfp_period(
    zp: Path | None, file_year: int, cd_cvm: str, ordem_exerc: str, label_year: int,
    num_acoes: float, fallback_pl_source: tuple[Path | None, int, str] | None = None,
) -> PeriodFinancials | None:
    """Carrega DRE + DFC_MI + PL de referência para um exercício comparativo de DFP."""
    if not zp:
        return None
    sc_dre, dre = read_statement_rows(zp, "dfp", "DRE", file_year, cd_cvm, ordem_exerc)
    sc_dfc, dfc = read_statement_rows(zp, "dfp", "DFC_MI", file_year, cd_cvm, ordem_exerc)
    pl_ref = _read_pl_controlador_ref(zp, file_year, cd_cvm, ordem_exerc, num_acoes)
    if pl_ref == 0.0 and fallback_pl_source is not None:
        fb_zp, fb_year, fb_ordem = fallback_pl_source
        pl_ref = _read_pl_controlador_ref(fb_zp, fb_year, cd_cvm, fb_ordem, num_acoes)
    return parse_dre_and_dfc(dre, dfc, sc_dre or sc_dfc, str(label_year), pl_controlador_ref_mi=pl_ref)


def _load_itr_data(
    zp_itr: Path | None, ano_itr: int, trimestre_itr: int | None,
    cd_cvm: str, num_acoes: float, has_rp_debt_dfp: bool,
) -> tuple[BalanceSheetSnapshot | None, PeriodFinancials | None, str | None, int | None]:
    """Carrega BP e DRE/DFC YTD do ITR mais recente (ou trimestre especificado)."""
    if not zp_itr:
        return None, None, None, None
    month_day = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}.get(trimestre_itr or 0)
    dt_filter = f"{ano_itr}-{month_day}" if month_day else None
    sc_bp, bpa, bpp = _read_bp_pair(zp_itr, "itr", ano_itr, cd_cvm, dt_refer_filter=dt_filter)
    probe_rows = bpa or bpp
    probe_dt = probe_rows[0].get("DT_REFER", "") if probe_rows else dt_filter
    sc_dfc, dfc_all = (
        read_statement_rows(zp_itr, "itr", "DFC_MI", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=probe_dt)
        if probe_dt else ("", [])
    )
    bp_itr = (
        parse_balance_sheet(
            bpa, bpp, sc_bp, num_acoes,
            include_generic_related_party_debt=_has_related_party_debt_in_dfc(dfc_all) or has_rp_debt_dfp,
        )
        if (bpa or bpp) else None
    )
    if bp_itr is None or not bp_itr.dt_refer:
        return bp_itr, None, None, None

    itr_dt = bp_itr.dt_refer
    trimestre = int(itr_dt[5:7]) // 3 if len(itr_dt) >= 7 else None
    sc_dre, dre_all = read_statement_rows(zp_itr, "itr", "DRE", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=itr_dt)
    if not dfc_all or itr_dt != probe_dt:
        sc_dfc, dfc_all = read_statement_rows(zp_itr, "itr", "DFC_MI", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=itr_dt)
    dre_ytd = [r for r in dre_all if r.get("DT_INI_EXERC", "").endswith("-01-01")] or dre_all
    ytd_parsed = parse_dre_and_dfc(
        dre_ytd, dfc_all, sc_dre or sc_dfc,
        f"{trimestre}T{str(ano_itr)[-2:]} YTD ({itr_dt})",
        pl_controlador_ref_mi=bp_itr.patrimonio_liquido_controlador_mi,
    )
    return bp_itr, ytd_parsed, itr_dt, trimestre


def _build_holding_snapshot(
    zp_ind: Path | None, prefix_ind: str, yr_ind: int, dt_ind: str | None,
    zp_dfp: Path | None, ano_dfp: int, cd_cvm: str, num_acoes: float,
) -> IndividualHoldingSnapshot | None:
    """Monta o snapshot individual (`ind`) da controladora para holdings (SOTP)."""
    if not zp_ind:
        return None
    sc_ind, bpa_ind, bpp_ind = _read_bp_pair(
        zp_ind, prefix_ind, yr_ind, cd_cvm, dt_refer_filter=dt_ind, preferred_scopes=("ind",),
    )
    if not bpa_ind and not bpp_ind:
        return None
    desp_adm, div_rec, dfc_dfp = 0.0, 0.0, []
    if zp_dfp:
        _, dre_dfp = read_statement_rows(zp_dfp, "dfp", "DRE", ano_dfp, cd_cvm, "ÚLTIMO", preferred_scopes=("ind",))
        _, dfc_dfp = read_statement_rows(zp_dfp, "dfp", "DFC_MI", ano_dfp, cd_cvm, "ÚLTIMO", preferred_scopes=("ind",))
        desp_adm = _extract_parent_ga_mi(dre_dfp)
        parsed_dfc = parse_dre_and_dfc([], dfc_dfp, "ind", str(ano_dfp)) if dfc_dfp else None
        div_rec = parsed_dfc.dividendos_jcp_recebidos_mi if parsed_dfc else 0.0

    has_rp = _has_related_party_debt_in_dfc(dfc_dfp)
    if not has_rp and prefix_ind == "itr":
        _, dfc_itr = read_statement_rows(
            zp_ind, prefix_ind, "DFC_MI", yr_ind, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_ind, preferred_scopes=("ind",)
        )
        has_rp = _has_related_party_debt_in_dfc(dfc_itr)

    bp_ind = parse_balance_sheet(bpa_ind, bpp_ind, sc_ind, num_acoes, include_generic_related_party_debt=has_rp)
    if bp_ind is None:
        return None
    return IndividualHoldingSnapshot(
        dt_refer=bp_ind.dt_refer,
        caixa_total_liquidez_mi=bp_ind.caixa_total_liquidez_mi,
        divida_bruta_ex_ifrs16_mi=bp_ind.divida_bruta_ex_ifrs16_mi,
        divida_liquida_ex_ifrs16_mi=bp_ind.divida_liquida_ex_ifrs16_mi,
        despesas_gerais_adm_anual_dfp_mi=round(desp_adm, 2),
        dividendos_jcp_recebidos_anual_dfp_mi=round(div_rec, 2),
    )


def _resolve_zip(doc_type: str, year: int, default_year: int, cache_dir: Path) -> tuple[Path | None, int]:
    zp = ensure_cvm_zip(doc_type, year, cache_dir=cache_dir)
    if zp is None and year == default_year:
        year -= 1
        zp = ensure_cvm_zip(doc_type, year, cache_dir=cache_dir)
    return zp, year


def _load_historical_periods(
    zp_curr: Path | None,
    zp_prev: Path | None,
    ano_dfp: int,
    cd_cvm: str,
    num_acoes: float,
    dre_t: list[dict[str, str]],
    dfc_t: list[dict[str, str]],
    sc_t: str,
    pl_ref_dfp: float,
) -> dict[int, PeriodFinancials]:
    """Monta a série histórica anual de até 3 exercícios (`T-2`, `T-1`, `T`)."""
    historico: dict[int, PeriodFinancials] = {}
    if zp_curr:
        if p_t := parse_dre_and_dfc(dre_t, dfc_t, sc_t, str(ano_dfp), pl_controlador_ref_mi=pl_ref_dfp):
            historico[ano_dfp] = p_t
    for target_yr, zp, file_yr, ordem, fb in (
        (ano_dfp - 1, zp_curr, ano_dfp, "PENÚLTIMO", (zp_prev, ano_dfp - 1, "ÚLTIMO")),
        (ano_dfp - 2, zp_prev, ano_dfp - 1, "PENÚLTIMO", None),
    ):
        if p := _load_dfp_period(zp, file_yr, cd_cvm, ordem, target_yr, num_acoes, fb):
            historico[target_yr] = p
    if (ano_dfp - 1) not in historico:
        if p_alt := _load_dfp_period(zp_prev, ano_dfp - 1, cd_cvm, "ÚLTIMO", ano_dfp - 1, num_acoes):
            historico[ano_dfp - 1] = p_alt
    return historico


def fetch_cvm_accounting_data(
    ticker: str,
    ano_dfp: int | None = None,
    ano_itr: int | None = None,
    trimestre_itr: int | None = None,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    reference_year: int | None = None,
) -> CvmAccountingDossier:
    """Busca e estrutura todos os dados contábeis da CVM para o `ticker`."""
    now_year = reference_year if reference_year is not None else datetime.datetime.now().year
    zp_dfp_curr, ano_dfp = _resolve_zip("DFP", ano_dfp if ano_dfp is not None else now_year - 1, now_year - 1, cache_dir)
    zp_dfp_prev = ensure_cvm_zip("DFP", ano_dfp - 1, cache_dir=cache_dir)
    zp_itr, ano_itr = _resolve_zip("ITR", ano_itr if ano_itr is not None else now_year, now_year, cache_dir)

    cd_cvm, cnpj_cia, denom_cia = resolve_cvm_company(ticker, [z for z in (zp_itr, zp_dfp_curr, zp_dfp_prev) if z])
    if not cd_cvm:
        raise ValueError(f"Não foi possível localizar o ticker '{ticker}' na base de Cias Abertas da CVM.")

    cap_row = (read_capital_rows(zp_itr, cnpj_cia or "", trimestre_itr=trimestre_itr) if zp_itr else None) or (
        read_capital_rows(zp_dfp_curr, cnpj_cia or "") if zp_dfp_curr else None
    )
    cap_social = parse_capital_structure(cap_row)
    num_acoes = cap_social.acoes_ex_tesouraria_mi if cap_social else 0.0

    # DFP Ano Base T
    sc_dre_t, dre_t = read_statement_rows(zp_dfp_curr, "dfp", "DRE", ano_dfp, cd_cvm, "ÚLTIMO")
    sc_dfc_t, dfc_t = read_statement_rows(zp_dfp_curr, "dfp", "DFC_MI", ano_dfp, cd_cvm, "ÚLTIMO")
    has_rp_dfp = _has_related_party_debt_in_dfc(dfc_t)
    sc_bp_dfp, bpa_dfp, bpp_dfp = _read_bp_pair(zp_dfp_curr, "dfp", ano_dfp, cd_cvm)
    bp_dfp = parse_balance_sheet(bpa_dfp, bpp_dfp, sc_bp_dfp, num_acoes, include_generic_related_party_debt=has_rp_dfp)

    # ITR recente + YTD
    bp_itr, itr_ytd, itr_dt, itr_tri = _load_itr_data(zp_itr, ano_itr, trimestre_itr, cd_cvm, num_acoes, has_rp_dfp)

    # Série Histórica de 3 Anos (T, T-1, T-2)
    pl_ref_dfp = bp_dfp.patrimonio_liquido_controlador_mi if bp_dfp else 0.0
    historico = _load_historical_periods(
        zp_dfp_curr, zp_dfp_prev, ano_dfp, cd_cvm, num_acoes, dre_t, dfc_t, sc_dre_t or sc_dfc_t, pl_ref_dfp
    )

    use_itr_ind = bool(zp_itr and itr_dt)
    controladora_ind = _build_holding_snapshot(
        zp_itr if use_itr_ind else zp_dfp_curr, "itr" if use_itr_ind else "dfp",
        ano_itr if use_itr_ind else ano_dfp, itr_dt if use_itr_ind else None,
        zp_dfp_curr, ano_dfp, cd_cvm, num_acoes,
    )

    anos_ord = sorted(historico.keys())
    fcff_com = [historico[y].fcff_contabil_com_ifrs16_mi for y in anos_ord]
    fcff_ex = [historico[y].fcff_contabil_ex_ifrs16_mi for y in anos_ord]

    return CvmAccountingDossier(
        ticker=ticker.strip().upper(),
        cd_cvm=cd_cvm,
        cnpj_cia=cnpj_cia,
        denom_cia=denom_cia,
        ano_base_dfp=ano_dfp,
        ano_itr=ano_itr,
        trimestre_itr=itr_tri,
        capital_social=cap_social,
        balanco_itr_recente=bp_itr,
        balanco_dfp_anual=bp_dfp,
        controladora_individual=controladora_ind,
        historico_anual={str(k): v for k, v in sorted(historico.items())},
        itr_acumulado_ytd=itr_ytd,
        resumo_series_dcf=DCFHistoricalSummary(
            anos=anos_ord,
            historico_fcff_com_ifrs16_mi=fcff_com,
            cagr_fcff_com_ifrs16_pct=_series_cagr_or_none(fcff_com),
            historico_fcff_ex_ifrs16_mi=fcff_ex,
            cagr_fcff_ex_ifrs16_pct=_series_cagr_or_none(fcff_ex),
        ),
    )
