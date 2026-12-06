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
    read_capital_rows,
    read_statement_rows,
    resolve_cvm_company,
    safe_float,
    scale_divisor,
)
from valuation_engine.schemas.ingestion import (
    BalanceSheetSnapshot,
    CapitalStructure,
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
    if ano_dfp is None:
        ano_dfp = now_year - 1
    if ano_itr is None:
        ano_itr = now_year

    # Baixar/Garantir DFP (T e T-1) e ITR (T+1 ou T)
    zp_dfp_curr = ensure_cvm_zip("DFP", ano_dfp, cache_dir=cache_dir)
    if zp_dfp_curr is None and ano_dfp == now_year - 1:
        ano_dfp = now_year - 2
        zp_dfp_curr = ensure_cvm_zip("DFP", ano_dfp, cache_dir=cache_dir)

    zp_dfp_prev = ensure_cvm_zip("DFP", ano_dfp - 1, cache_dir=cache_dir)
    zp_itr = ensure_cvm_zip("ITR", ano_itr, cache_dir=cache_dir)
    if zp_itr is None and ano_itr == now_year:
        ano_itr = now_year - 1
        zp_itr = ensure_cvm_zip("ITR", ano_itr, cache_dir=cache_dir)

    available_zips = [z for z in (zp_itr, zp_dfp_curr, zp_dfp_prev) if z is not None]
    cd_cvm, cnpj_cia, denom_cia = resolve_cvm_company(ticker, available_zips)
    if not cd_cvm:
        raise ValueError(
            f"Não foi possível localizar o ticker '{ticker}' na base de Cias Abertas da CVM."
        )

    # 1. Composição do Capital (prioriza ITR mais recente, fallback para DFP)
    cap_row = None
    if zp_itr:
        cap_row = read_capital_rows(zp_itr, cnpj_cia or "", trimestre_itr=trimestre_itr)
    if not cap_row and zp_dfp_curr:
        cap_row = read_capital_rows(zp_dfp_curr, cnpj_cia or "")
    cap_social: CapitalStructure | None = parse_capital_structure(cap_row)

    num_acoes_ex_tes_mi = cap_social.acoes_ex_tesouraria_mi if cap_social else 0.0

    # 2. Balanço Patrimonial no DFP (Ano Base T)
    scope_bp_dfp, bpa_dfp = read_statement_rows(zp_dfp_curr, "dfp", "BPA", ano_dfp, cd_cvm, "ÚLTIMO")
    _, bpp_dfp = read_statement_rows(zp_dfp_curr, "dfp", "BPP", ano_dfp, cd_cvm, "ÚLTIMO")
    bp_dfp_parsed: BalanceSheetSnapshot | None = parse_balance_sheet(
        bpa_dfp, bpp_dfp, scope_bp_dfp, num_acoes_ex_tes_mi
    )

    # 3. Balanço Patrimonial no ITR mais recente
    bp_itr_parsed: BalanceSheetSnapshot | None = None
    itr_dt_refer: str | None = None
    itr_trimestre_detectado: int | None = None
    if zp_itr:
        dt_filter = None
        if trimestre_itr is not None:
            month_day = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}.get(trimestre_itr)
            if month_day:
                dt_filter = f"{ano_itr}-{month_day}"
        scope_bp_itr, bpa_itr = read_statement_rows(
            zp_itr, "itr", "BPA", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_filter
        )
        _, bpp_itr = read_statement_rows(
            zp_itr, "itr", "BPP", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_filter
        )
        if bpa_itr or bpp_itr:
            bp_itr_parsed = parse_balance_sheet(bpa_itr, bpp_itr, scope_bp_itr, num_acoes_ex_tes_mi)
            if bp_itr_parsed is not None:
                itr_dt_refer = bp_itr_parsed.dt_refer
                if itr_dt_refer and len(itr_dt_refer) >= 7:
                    mes = int(itr_dt_refer[5:7])
                    itr_trimestre_detectado = mes // 3

    # 4. Série Histórica de 3 Anos (T-2, T-1, T) de DRE e DFC
    pl_ref_dfp = bp_dfp_parsed.patrimonio_liquido_controlador_mi if bp_dfp_parsed else 0.0
    historico_anual: dict[int, PeriodFinancials] = {}

    if zp_dfp_curr:
        sc_dre_t, dre_t = read_statement_rows(zp_dfp_curr, "dfp", "DRE", ano_dfp, cd_cvm, "ÚLTIMO")
        sc_dfc_t, dfc_t = read_statement_rows(zp_dfp_curr, "dfp", "DFC_MI", ano_dfp, cd_cvm, "ÚLTIMO")
        parsed_t = parse_dre_and_dfc(
            dre_t, dfc_t, sc_dre_t or sc_dfc_t, str(ano_dfp), pl_controlador_ref_mi=pl_ref_dfp
        )
        if parsed_t is not None:
            historico_anual[ano_dfp] = parsed_t

        # Ano T-1 (PENÚLTIMO do DFP T — já reapresentado na mesma base comparativa!)
        sc_dre_t1, dre_t1 = read_statement_rows(zp_dfp_curr, "dfp", "DRE", ano_dfp, cd_cvm, "PENÚLTIMO")
        sc_dfc_t1, dfc_t1 = read_statement_rows(zp_dfp_curr, "dfp", "DFC_MI", ano_dfp, cd_cvm, "PENÚLTIMO")
        parsed_t1 = parse_dre_and_dfc(dre_t1, dfc_t1, sc_dre_t1 or sc_dfc_t1, str(ano_dfp - 1))
        if parsed_t1 is not None:
            historico_anual[ano_dfp - 1] = parsed_t1

    # Ano T-2 (PENÚLTIMO do DFP T-1)
    if zp_dfp_prev:
        sc_dre_t2, dre_t2 = read_statement_rows(
            zp_dfp_prev, "dfp", "DRE", ano_dfp - 1, cd_cvm, "PENÚLTIMO"
        )
        sc_dfc_t2, dfc_t2 = read_statement_rows(
            zp_dfp_prev, "dfp", "DFC_MI", ano_dfp - 1, cd_cvm, "PENÚLTIMO"
        )
        parsed_t2 = parse_dre_and_dfc(dre_t2, dfc_t2, sc_dre_t2 or sc_dfc_t2, str(ano_dfp - 2))
        if parsed_t2 is not None:
            historico_anual[ano_dfp - 2] = parsed_t2
        elif (ano_dfp - 1) not in historico_anual:
            sc_dre_t1_alt, dre_t1_alt = read_statement_rows(
                zp_dfp_prev, "dfp", "DRE", ano_dfp - 1, cd_cvm, "ÚLTIMO"
            )
            sc_dfc_t1_alt, dfc_t1_alt = read_statement_rows(
                zp_dfp_prev, "dfp", "DFC_MI", ano_dfp - 1, cd_cvm, "ÚLTIMO"
            )
            parsed_t1_alt = parse_dre_and_dfc(
                dre_t1_alt, dfc_t1_alt, sc_dre_t1_alt or sc_dfc_t1_alt, str(ano_dfp - 1)
            )
            if parsed_t1_alt is not None:
                historico_anual[ano_dfp - 1] = parsed_t1_alt

    # 5. DRE e DFC do ITR (Acumulado no Ano YTD)
    itr_ytd_parsed: PeriodFinancials | None = None
    if zp_itr and itr_dt_refer:
        sc_dre_itr, dre_itr_all = read_statement_rows(
            zp_itr, "itr", "DRE", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=itr_dt_refer
        )
        sc_dfc_itr, dfc_itr_all = read_statement_rows(
            zp_itr, "itr", "DFC_MI", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=itr_dt_refer
        )
        dre_itr_ytd = [r for r in dre_itr_all if r.get("DT_INI_EXERC", "").endswith("-01-01")]
        if not dre_itr_ytd:
            dre_itr_ytd = dre_itr_all
        label_itr = f"{itr_trimestre_detectado}T{str(ano_itr)[-2:]} YTD ({itr_dt_refer})"
        pl_ref_itr = bp_itr_parsed.patrimonio_liquido_controlador_mi if bp_itr_parsed else 0.0
        itr_ytd_parsed = parse_dre_and_dfc(
            dre_itr_ytd,
            dfc_itr_all,
            sc_dre_itr or sc_dfc_itr,
            label_itr,
            pl_controlador_ref_mi=pl_ref_itr,
        )

    # 5.5 Visão Controladora Individual (IND) para Holdings (SOTP)
    controladora_ind: IndividualHoldingSnapshot | None = None
    zp_for_ind = zp_itr if (zp_itr and itr_dt_refer) else zp_dfp_curr
    prefix_ind = "itr" if (zp_itr and itr_dt_refer) else "dfp"
    yr_ind = ano_itr if (zp_itr and itr_dt_refer) else ano_dfp
    dt_ind = itr_dt_refer if (zp_itr and itr_dt_refer) else None

    if zp_for_ind:
        sc_bpa_ind, bpa_ind_rows = read_statement_rows(
            zp_for_ind,
            prefix_ind,
            "BPA",
            yr_ind,
            cd_cvm,
            "ÚLTIMO",
            dt_refer_filter=dt_ind,
            preferred_scopes=("ind",),
        )
        _, bpp_ind_rows = read_statement_rows(
            zp_for_ind,
            prefix_ind,
            "BPP",
            yr_ind,
            cd_cvm,
            "ÚLTIMO",
            dt_refer_filter=dt_ind,
            preferred_scopes=("ind",),
        )
        bp_ind_parsed = (
            parse_balance_sheet(bpa_ind_rows, bpp_ind_rows, sc_bpa_ind, num_acoes_ex_tes_mi)
            if (bpa_ind_rows or bpp_ind_rows)
            else None
        )

        desp_adm_ind_anual = 0.0
        div_rec_ind_anual = 0.0
        if zp_dfp_curr:
            _, dre_ind_dfp = read_statement_rows(
                zp_dfp_curr, "dfp", "DRE", ano_dfp, cd_cvm, "ÚLTIMO", preferred_scopes=("ind",)
            )
            _, dfc_ind_dfp = read_statement_rows(
                zp_dfp_curr, "dfp", "DFC_MI", ano_dfp, cd_cvm, "ÚLTIMO", preferred_scopes=("ind",)
            )
            if dre_ind_dfp:
                div_d = scale_divisor(dre_ind_dfp[0].get("ESCALA_MOEDA", "MIL"))
                for r in dre_ind_dfp:
                    if (
                        r.get("CD_CONTA") == "3.04.02"
                        or "gerais e administrativas" in r.get("DS_CONTA", "").lower()
                    ):
                        desp_adm_ind_anual = abs(safe_float(r.get("VL_CONTA")) / div_d)
                        break
            if dfc_ind_dfp:
                parsed_ind_dfc = parse_dre_and_dfc([], dfc_ind_dfp, "ind", str(ano_dfp))
                if parsed_ind_dfc is not None:
                    div_rec_ind_anual = parsed_ind_dfc.dividendos_jcp_recebidos_mi

        if bp_ind_parsed is not None:
            controladora_ind = IndividualHoldingSnapshot(
                dt_refer=bp_ind_parsed.dt_refer,
                caixa_total_liquidez_mi=bp_ind_parsed.caixa_total_liquidez_mi,
                divida_bruta_ex_ifrs16_mi=bp_ind_parsed.divida_bruta_ex_ifrs16_mi,
                divida_liquida_ex_ifrs16_mi=bp_ind_parsed.divida_liquida_ex_ifrs16_mi,
                despesas_gerais_adm_anual_dfp_mi=round(desp_adm_ind_anual, 2),
                dividendos_jcp_recebidos_anual_dfp_mi=round(div_rec_ind_anual, 2),
            )

    # 6. Vetor histórico de FCFF e CAGR (3 anos) pronto para pipeline/CLI
    anos_ord = sorted(historico_anual.keys())
    hist_fcff_com_ifrs16 = [historico_anual[y].fcff_contabil_com_ifrs16_mi for y in anos_ord]
    hist_fcff_ex_ifrs16 = [historico_anual[y].fcff_contabil_ex_ifrs16_mi for y in anos_ord]

    return CvmAccountingDossier(
        ticker=ticker.strip().upper(),
        cd_cvm=cd_cvm,
        cnpj_cia=cnpj_cia,
        denom_cia=denom_cia,
        ano_base_dfp=ano_dfp,
        ano_itr=ano_itr,
        trimestre_itr=itr_trimestre_detectado,
        capital_social=cap_social,
        balanco_itr_recente=bp_itr_parsed,
        balanco_dfp_anual=bp_dfp_parsed,
        controladora_individual=controladora_ind,
        historico_anual={str(k): v for k, v in sorted(historico_anual.items())},
        itr_acumulado_ytd=itr_ytd_parsed,
        resumo_series_dcf=DCFHistoricalSummary(
            anos=anos_ord,
            historico_fcff_com_ifrs16_mi=hist_fcff_com_ifrs16,
            cagr_fcff_com_ifrs16_pct=_series_cagr_or_none(hist_fcff_com_ifrs16),
            historico_fcff_ex_ifrs16_mi=hist_fcff_ex_ifrs16,
            cagr_fcff_ex_ifrs16_pct=_series_cagr_or_none(hist_fcff_ex_ifrs16),
        ),
    )
