"""Parsers contábeis puros (zero I/O) para demonstrações CVM em R$ Milhões."""

from collections.abc import Callable
from typing import Literal

from valuation_engine.ingestion.cvm_reader import norm_text, safe_float, scale_divisor
from valuation_engine.schemas.ingestion import (
    AccountLine,
    BalanceSheetSnapshot,
    CapitalStructure,
    PeriodFinancials,
)
from valuation_engine.schemas.inputs import FCFFComponents
from valuation_engine.steps.normalization import derive_fcff

AccountMap = dict[str, tuple[str, float]]

_LEASE_EXCL_KWS = ("provis", "multa", "rescis", "conting")
_RP_DEBT_KWS = ("mutuo", "emprestim", "financiamento", "debentur", "divida")
_RP_COMM_KWS = (
    "fornecedor", "comercia", "contas a pagar", "dividendo", "jcp", "jscp",
    "servic", "aluguel", "adiantamento", "tributo", "imposto", "receita diferida", "arrendamento", "leasing",
)
_REG_LIAB_KWS = ("passivo regulat", "passivo financeiro setorial", "devolucao consumidores")
_ACTUARIAL_KWS = (
    "aposentadoria e assistencia medica", "entidade de previdencia privada",
    "beneficios a empregados", "beneficios pos-emprego",
)
_CPC25_POS_KWS = ("provis", "conting", "risco", "multa", "rescis")
_CPC25_EXCL_KWS = (
    "desmobiliza", "pessoal", "empregado", "aposentadoria", "atuari",
    "pos-emprego", "previdencia privada", "diferid", "regulat", "setorial", "outros passivos",
)
_DA_EXCL_KWS = ("custo amortizado", "receitas amortizadas", "a amortizar", "subvenc", "diferid", "custo de transac", "agio", "premio")
_DFC_DEBT_KWS = ("emprestim", "financiament", "debentur")
_LEASE_KWS = ("arrendamento", "leasing")
_INTEREST_PAID_KWS = ("juros pagos", "encargos de dividas", "pagamento de juros", "pagamentos de juros")
_CAPEX_KWS = ("imobilizado", "intangivel", "ativo contratual", "ativos biologicos")
_MEP_KWS = ("participacoes societarias", "resultado de investimentos", "resultado em investimentos")
_MEP_EXCL_KWS = ("alienacao", "venda", "baixa", "propriedade", "impairment")
_DIVIDEND_KWS = ("dividendo", "juros sobre o capital", "juros sobre capital", "jscp", "jcp")


def _build_account_map(rows: list[dict[str, str]], divisor: float) -> AccountMap:
    return {r["CD_CONTA"]: (r["DS_CONTA"], safe_float(r.get("VL_CONTA")) / divisor) for r in rows}


def _collect_matching_accounts(
    account_map: AccountMap,
    predicate: Callable[[str, str, float], bool],
    *,
    prefixes: tuple[str, ...] = (),
    exclude_prefixes: tuple[str, ...] = (),
) -> list[tuple[str, float]]:
    """Retorna `(cd_conta, valor_mi)` sem dupla contagem pai/filho."""
    matched: list[tuple[str, float]] = []
    matched_codes: list[str] = []
    for cd, (ds, v) in sorted(account_map.items()):
        if abs(v) <= 1e-6 or (prefixes and not cd.startswith(prefixes)):
            continue
        if exclude_prefixes and any(cd == p or cd.startswith(p + ".") for p in exclude_prefixes):
            continue
        if predicate(cd, norm_text(ds), v) and not any(cd.startswith(prev + ".") for prev in matched_codes):
            matched_codes.append(cd)
            matched.append((cd, v))
    return matched


def _sum_matching_accounts(
    account_map: AccountMap,
    predicate: Callable[[str, str, float], bool],
    *,
    prefixes: tuple[str, ...] = (),
    exclude_prefixes: tuple[str, ...] = (),
) -> float:
    return sum(v for _, v in _collect_matching_accounts(account_map, predicate, prefixes=prefixes, exclude_prefixes=exclude_prefixes))


def parse_capital_structure(best_row: dict[str, str] | None) -> CapitalStructure | None:
    """Converte a linha selecionada de `composicao_capital` em `CapitalStructure`."""
    if not best_row:
        return None
    on_tot = safe_float(best_row.get("QT_ACAO_ORDIN_CAP_INTEGR"))
    pn_tot = safe_float(best_row.get("QT_ACAO_PREF_CAP_INTEGR"))
    tot = safe_float(best_row.get("QT_ACAO_TOTAL_CAP_INTEGR"))
    on_tes = safe_float(best_row.get("QT_ACAO_ORDIN_TESOURO"))
    pn_tes = safe_float(best_row.get("QT_ACAO_PREF_TESOURO"))
    tot_tes = safe_float(best_row.get("QT_ACAO_TOTAL_TESOURO"))

    # Algumas cias (ex: ITSA4, CXSE3) reportam ações em MILHARES; nenhuma cia B3 tem < 50M em unidades.
    div = 1_000.0 if (0 < tot < 50_000_000) else 1_000_000.0
    escala: Literal["MILHAR", "UNIDADE"] = "MILHAR" if div == 1_000.0 else "UNIDADE"

    return CapitalStructure(
        dt_refer=best_row.get("DT_REFER", ""),
        versao=int(best_row.get("VERSAO", "1") or 1),
        escala_acoes_detectada=escala,
        acoes_on_total_mi=round(on_tot / div, 4),
        acoes_pn_total_mi=round(pn_tot / div, 4),
        acoes_total_emitidas_mi=round(tot / div, 4),
        acoes_tesouraria_mi=round(tot_tes / div, 4),
        acoes_on_ex_tesouraria_mi=round(max(0.0, on_tot - on_tes) / div, 4),
        acoes_pn_ex_tesouraria_mi=round(max(0.0, pn_tot - pn_tes) / div, 4),
        acoes_ex_tesouraria_mi=round(max(0.0, tot - tot_tes) / div, 4),
    )


def _extract_cash(bpa_map: AccountMap, scope: str, is_bank_schema: bool) -> tuple[float, float]:
    if is_bank_schema:
        return bpa_map.get("1.01", ("", 0.0))[1], 0.0
    caixa = bpa_map.get("1.01.01", ("", 0.0))[1]
    aplic = bpa_map.get("1.01.02", ("", 0.0))[1]
    # Em holdings individuais (scope == "ind"), títulos FVPL em 1.01.02.* são stakes não-caixa.
    if scope == "ind" and abs(aplic) > 1e-6:
        fvpl = _sum_matching_accounts(bpa_map, lambda _, ds, __: "titulos designados a valor justo" in ds, prefixes=("1.01.02.",))
        aplic = max(0.0, aplic - fvpl)
    return caixa, aplic


def _is_lease_line(cd: str, ds: str, _: float) -> bool:
    if any(ex in ds for ex in _LEASE_EXCL_KWS):
        return False
    # Em 2.01.06.*/2.02.04.* ("Outras Provisões"), exige rótulo explícito de passivo/arrendamento a pagar.
    if cd.startswith(("2.01.06.", "2.02.04.")):
        return "arrendamento" in ds and any(k in ds for k in ("passivo", "mercantil", "a pagar"))
    return any(k in ds for k in _LEASE_KWS)


def _extract_leases(bpp_map: AccountMap, is_bank_schema: bool) -> tuple[float, float, float, float, list[str]]:
    excl = ("2.07", "2.08") if is_bank_schema else ("2.03", "2.01.06.01", "2.02.04.01")
    matched = _collect_matching_accounts(bpp_map, _is_lease_line, exclude_prefixes=excl)
    in_cp = sum(v for cd, v in matched if cd.startswith("2.01.04."))
    in_lp = sum(v for cd, v in matched if cd.startswith("2.02.01."))
    out_cp = sum(v for cd, v in matched if cd.startswith("2.01.") and not cd.startswith("2.01.04."))
    out_lp = sum(v for cd, v in matched if cd.startswith("2.02.") and not cd.startswith("2.02.01."))
    return in_cp, in_lp, out_cp, out_lp, [cd for cd, _ in matched]


def _rp_debt_for_account(bpp_map: AccountMap, rp_code: str, include_generic: bool) -> float:
    rp_ds, rp_v = norm_text(bpp_map[rp_code][0]), bpp_map[rp_code][1]
    if "partes relacionadas" not in rp_ds or any(k in rp_ds for k in _LEASE_KWS):
        return 0.0
    if any(k in rp_ds for k in _RP_DEBT_KWS):
        return rp_v
    children = [norm_text(ds) for cd, (ds, v) in bpp_map.items() if cd.startswith(rp_code + ".") and abs(v) > 1e-6]
    if any(any(k in ds for k in _RP_DEBT_KWS) for ds in children):
        return _sum_matching_accounts(bpp_map, lambda _, ds, __: any(k in ds for k in _RP_DEBT_KWS), prefixes=(rp_code + ".",))
    if any(any(k in ds for k in _RP_COMM_KWS) for ds in children):
        return _sum_matching_accounts(bpp_map, lambda _, ds, __: not any(k in ds for k in _RP_COMM_KWS), prefixes=(rp_code + ".",)) if include_generic else 0.0
    return rp_v if include_generic else 0.0


def _extract_related_party_debt(
    bpp_map: AccountMap, lease_codes: list[str], include_generic: bool
) -> tuple[float, float, list[str]]:
    rp_cp, rp_lp, rp_codes = 0.0, 0.0, []
    for rp_code, is_cp in (("2.01.05.01", True), ("2.02.02.01", False)):
        if rp_code in bpp_map and rp_code not in lease_codes:
            val = _rp_debt_for_account(bpp_map, rp_code, include_generic)
            if abs(val) > 1e-6:
                rp_codes.append(rp_code)
                rp_cp, rp_lp = (rp_cp + val, rp_lp) if is_cp else (rp_cp, rp_lp + val)
    return rp_cp, rp_lp, rp_codes


def _is_hedge_derivative(ds: str) -> bool:
    return "derivativ" in ds and not any(k in ds for k in _LEASE_KWS) and not ("trading" in ds and "hedge" not in ds)


def _sum_derivative_side(
    account_map: AccountMap, prefixes: tuple[str, ...], cp_prefix: str, exclude_prefixes: tuple[str, ...] = ()
) -> tuple[bool, float, float]:
    has_line = any(
        _is_hedge_derivative(norm_text(ds))
        for cd, (ds, _) in account_map.items()
        if cd.startswith(prefixes) and not any(cd == p or cd.startswith(p + ".") for p in exclude_prefixes)
    )
    matched = _collect_matching_accounts(
        account_map, lambda _, ds, __: _is_hedge_derivative(ds), prefixes=prefixes, exclude_prefixes=exclude_prefixes
    )
    return has_line, sum(v for cd, v in matched if cd.startswith(cp_prefix)), sum(v for cd, v in matched if not cd.startswith(cp_prefix))


def _extract_net_derivatives(bpa_map: AccountMap, bpp_map: AccountMap, rp_codes: list[str]) -> tuple[float, float]:
    has_liab, liab_cp, liab_lp = _sum_derivative_side(bpp_map, ("2.01.05.", "2.02.02."), "2.01.", tuple(rp_codes))
    has_asset, asset_cp, asset_lp = _sum_derivative_side(bpa_map, ("1.01.08.", "1.02.01."), "1.01.")
    return (liab_cp - asset_cp, liab_lp - asset_lp) if (has_liab and has_asset) else (0.0, 0.0)


def _extract_cpc25(
    bpp_map: AccountMap, is_bank_schema: bool, exclude_prefixes: tuple[str, ...], non_cpc25_sub_codes: list[str]
) -> tuple[float, float, float]:
    """Extrai provisões CPC 25 totais e sua abertura fiscal vs. trabalhista/cível."""
    def _is_cpc25(cd: str, ds: str, _: float) -> bool:
        if any(k in ds for k in ("provisoes fiscais", "provisoes trabalhistas", "provisoes civeis")):
            return True
        if is_bank_schema:
            return False
        if cd in ("2.01.06.01", "2.02.04.01"):
            return True
        if not cd.startswith(("2.01.06.", "2.02.04.")) or cd in ("2.01.06.02", "2.02.04.02"):
            return False
        if any(ex in ds for ex in _CPC25_EXCL_KWS) or (
            any(k in ds for k in _LEASE_KWS) and not any(k in ds for k in _LEASE_EXCL_KWS)
        ):
            return False
        return cd.startswith(("2.01.06.01.", "2.02.04.01.")) or any(k in ds for k in _CPC25_POS_KWS)

    prov_items = _collect_matching_accounts(bpp_map, _is_cpc25, exclude_prefixes=exclude_prefixes)
    prov_codes = [cd for cd, _ in prov_items]
    provisoes = sum(v for _, v in prov_items)
    # Evita dupla contagem caso Passivo Atuarial ou Regulatório seja filho de um cabeçalho CPC 25.
    for sub_cd in dict.fromkeys(non_cpc25_sub_codes):
        if any(sub_cd.startswith(prov_cd + ".") for prov_cd in prov_codes):
            provisoes -= bpp_map[sub_cd][1]

    prov_fiscal, prov_trab = 0.0, 0.0
    for cd, (ds_raw, v) in sorted(bpp_map.items()):
        if abs(v) <= 1e-6 or not cd.startswith(("2.01.06.01.", "2.02.04.01.")):
            continue
        ds = norm_text(ds_raw)
        if "fisca" in ds or "tribut" in ds:
            prov_fiscal += v
        elif any(k in ds for k in ("trabalhist", "civeis", "outros riscos", "previdenci")):
            prov_trab += v
    return max(0.0, provisoes), prov_fiscal, prov_trab


def _extract_provisions_and_regulatory(
    bpa_map: AccountMap, bpp_map: AccountMap, is_bank_schema: bool, lease_codes: list[str]
) -> tuple[float, float, float, float, float, float]:
    ativo_reg = _sum_matching_accounts(bpa_map, lambda _, ds, __: "ativo financeiro setorial" in ds or "ativo regulat" in ds)
    pl_excl = ("2.07", "2.08") if is_bank_schema else ("2.03",)
    reg_items = _collect_matching_accounts(bpp_map, lambda _, ds, __: any(k in ds for k in _REG_LIAB_KWS), exclude_prefixes=pl_excl)
    reg_codes = [cd for cd, _ in reg_items]
    act_items = _collect_matching_accounts(
        bpp_map, lambda _, ds, __: any(k in ds for k in _ACTUARIAL_KWS), exclude_prefixes=pl_excl + tuple(reg_codes)
    )
    act_codes = [cd for cd, _ in act_items]
    prov, p_fisc, p_trab = _extract_cpc25(
        bpp_map, is_bank_schema, pl_excl + tuple(reg_codes + act_codes + lease_codes), act_codes + reg_codes
    )
    return prov, p_fisc, p_trab, sum(v for _, v in act_items), sum(v for _, v in reg_items), ativo_reg


def _extract_equity(bpp_map: AccountMap, num_acoes_ex_tes_mi: float) -> tuple[float, float, float, float]:
    pl_cons, minorias, pl_ctrl = 0.0, 0.0, 0.0
    for cd in ("2.03", "2.07", "2.08"):
        if cd in bpp_map and "patrimonio liquido" in norm_text(bpp_map[cd][0]):
            pl_cons = bpp_map[cd][1]
            for sub_cd, (sub_ds, sub_v) in bpp_map.items():
                if sub_cd.startswith(cd + "."):
                    s_ds = norm_text(sub_ds)
                    if "atribuido ao controlador" in s_ds:
                        pl_ctrl = sub_v
                    elif "nao controladores" in s_ds:
                        minorias = sub_v
            pl_ctrl = pl_ctrl if pl_ctrl != 0.0 else (pl_cons - minorias)
            break
    vpa = round(pl_ctrl / num_acoes_ex_tes_mi, 4) if num_acoes_ex_tes_mi > 0 else 0.0
    return pl_cons, minorias, pl_ctrl, vpa


def parse_balance_sheet(
    bpa_rows: list[dict[str, str]],
    bpp_rows: list[dict[str, str]],
    scope: str,
    num_acoes_ex_tes_mi: float,
    *,
    include_generic_related_party_debt: bool = True,
) -> BalanceSheetSnapshot | None:
    """Sintetiza o Balanço Patrimonial (BPA + BPP) em R$ Milhões com separação exata
    de Dívida Financeira Bruta ex-IFRS 16, Passivo de Arrendamento IFRS 16, Caixa,
    Provisões (CPC 25), Passivos Regulatórios/Atuariais e Patrimônio Líquido.
    """
    if not bpa_rows and not bpp_rows:
        return None
    sample = (bpa_rows or bpp_rows)[0]
    divisor = scale_divisor(sample.get("ESCALA_MOEDA", "MIL"))
    bpa_map = _build_account_map(bpa_rows, divisor)
    bpp_map = _build_account_map(bpp_rows, divisor)
    is_bank = "1.01" in bpa_map and "caixa" in norm_text(bpa_map["1.01"][0])

    caixa, aplic = _extract_cash(bpa_map, scope, is_bank)
    caixa_tot = caixa + aplic
    emp_cp = bpp_map.get("2.01.04", ("", 0.0))[1] if not is_bank else 0.0
    emp_lp = bpp_map.get("2.02.01", ("", 0.0))[1] if not is_bank else 0.0
    in_cp, in_lp, out_cp, out_lp, lease_codes = _extract_leases(bpp_map, is_bank)

    if is_bank:
        rp_cp, rp_lp, d_cp, d_lp = 0.0, 0.0, 0.0, 0.0
    else:
        rp_cp, rp_lp, rp_codes = _extract_related_party_debt(bpp_map, lease_codes, include_generic_related_party_debt)
        d_cp, d_lp = _extract_net_derivatives(bpa_map, bpp_map, rp_codes)

    div_cp = max(0.0, emp_cp - in_cp) + rp_cp + d_cp
    div_lp = max(0.0, emp_lp - in_lp) + rp_lp + d_lp
    div_ex = div_cp + div_lp
    arr_cp, arr_lp = in_cp + out_cp, in_lp + out_lp
    arr_tot = arr_cp + arr_lp
    div_com = div_ex + arr_tot

    prov, p_fisc, p_trab, p_act, p_reg, a_reg = _extract_provisions_and_regulatory(bpa_map, bpp_map, is_bank, lease_codes)
    pct_ded = round((p_trab / (p_fisc + p_trab)) * 100.0, 2) if (p_fisc + p_trab) > 0 else None
    pl_cons, minorias, pl_ctrl, vpa = _extract_equity(bpp_map, num_acoes_ex_tes_mi)

    detalhes = [
        AccountLine(conta=cd, descricao=ds, valor_mi=round(v, 2))
        for cd, (ds, v) in sorted(bpp_map.items())
        if abs(v) >= 1.0 and cd.startswith(("2.01.04", "2.01.05", "2.01.06", "2.02.01", "2.02.02", "2.02.04", "2.03", "2.04", "2.07", "2.08"))
    ]

    return BalanceSheetSnapshot(
        dt_refer=sample.get("DT_REFER", ""),
        dt_fim_exerc=sample.get("DT_FIM_EXERC", ""),
        escopo=scope,
        is_bank_schema=is_bank,
        caixa_e_equivalentes_mi=round(caixa, 2),
        aplicacoes_financeiras_cp_mi=round(aplic, 2),
        caixa_total_liquidez_mi=round(caixa_tot, 2),
        divida_cp_ex_ifrs16_mi=round(div_cp, 2),
        divida_lp_ex_ifrs16_mi=round(div_lp, 2),
        divida_bruta_ex_ifrs16_mi=round(div_ex, 2),
        passivo_arrendamento_ifrs16_cp_mi=round(arr_cp, 2),
        passivo_arrendamento_ifrs16_lp_mi=round(arr_lp, 2),
        passivo_arrendamento_ifrs16_total_mi=round(arr_tot, 2),
        divida_bruta_com_ifrs16_mi=round(div_com, 2),
        divida_liquida_ex_ifrs16_mi=round(div_ex - caixa_tot, 2),
        divida_liquida_com_ifrs16_mi=round(div_com - caixa_tot, 2),
        provisoes_contingencias_cpc25_mi=round(prov, 2),
        provisoes_fiscais_mi=round(p_fisc, 2),
        provisoes_trabalhistas_civeis_mi=round(p_trab, 2),
        pct_contingencia_dedutivel_cvm=pct_ded,
        passivo_atuarial_previdencia_mi=round(p_act, 2),
        passivo_regulatorio_bruto_mi=round(p_reg, 2),
        ativo_regulatorio_bruto_mi=round(a_reg, 2),
        passivo_regulatorio_liquido_mi=round(p_reg - a_reg, 2),
        patrimonio_liquido_consolidado_mi=round(pl_cons, 2),
        participacao_nao_controladores_mi=round(minorias, 2),
        patrimonio_liquido_controlador_mi=round(pl_ctrl, 2),
        vpa_controlador_rs=vpa,
        detalhes_passivo=detalhes,
    )


def _extract_dre_metrics(dre_map: AccountMap) -> dict[str, float]:
    """Extrai métricas principais da DRE (Receita, EBIT, MEP, Resultado Financeiro e Lucro)."""
    m: dict[str, float] = {
        "receita_liq": dre_map.get("3.01", ("", 0.0))[1],
        "res_bruto": dre_map.get("3.03", ("", 0.0))[1],
        "ebit": 0.0, "res_fin": 0.0, "desp_fin": 0.0,
        "ebt": 0.0, "ir_csll": 0.0, "lucro_consolidado": 0.0, "lucro_controlador": 0.0,
    }
    for cd, (ds_raw, v) in sorted(dre_map.items()):
        ds = norm_text(ds_raw)
        if "antes do resultado financeiro e dos tributos" in ds:
            m["ebit"] = v
        elif cd in ("3.06", "3.08") and "resultado financeiro" in ds:
            m["res_fin"] = v
        elif "despesas financeiras" in ds and len(cd) <= 7:
            m["desp_fin"] = v
        elif "antes dos tributos sobre o lucro" in ds:
            m["ebt"] = v
        elif "imposto de renda e contribuicao social" in ds and len(cd) <= 4:
            m["ir_csll"] = v
        elif ("consolidado do periodo" in ds or "lucro/prejuizo do periodo" in ds) and len(cd) <= 4:
            m["lucro_consolidado"] = v
        elif "empresa controladora" in ds and cd.startswith(("3.09", "3.11", "3.13")):
            m["lucro_controlador"] = v

    m["equiv_patr"] = _sum_matching_accounts(
        dre_map,
        lambda _, ds, __: "equivalencia patrimonial" in ds
        or (any(k in ds for k in _MEP_KWS) and not any(ex in ds for ex in _MEP_EXCL_KWS)),
        prefixes=("3.04.", "3.05.", "3.06", "3.07."),
    )
    m["lucro_controlador"] = m["lucro_controlador"] or m["lucro_consolidado"]
    if m["ebit"] == 0.0:
        m["ebit"] = m["ebt"] - m["res_fin"]
    return m


def _extract_dfc_metrics(dfc_map: AccountMap) -> dict[str, float]:
    """Extrai fluxos de caixa, D&A, juros pagos, arrendamentos, Capex e dividendos da DFC."""
    d: dict[str, float] = {
        "fco": dfc_map.get("6.01", ("", 0.0))[1], "fci": dfc_map.get("6.02", ("", 0.0))[1],
        "fcf_fin": dfc_map.get("6.03", ("", 0.0))[1], "d_and_a": 0.0, "juros_fco": 0.0,
        "juros_fin": 0.0, "juros_arr_fco": 0.0, "juros_arr_fin": 0.0, "principal_arr": 0.0,
        "capex": 0.0, "div_pagos": 0.0, "div_recebidos": 0.0,
    }
    for cd, (ds_raw, v) in sorted(dfc_map.items()):
        if abs(v) <= 1e-6:
            continue
        ds = norm_text(ds_raw)
        has_lease = any(k in ds for k in _LEASE_KWS)
        has_debt = any(k in ds for k in _DFC_DEBT_KWS)
        if cd.startswith("6.01.01.") and any(k in ds for k in ("deprecia", "amortizac")) and not any(ex in ds for ex in _DA_EXCL_KWS) and (v > 0 or "deprecia" in ds):
            d["d_and_a"] += v
        if cd.startswith(("6.01.02.", "6.01.03.")) and any(k in ds for k in _INTEREST_PAID_KWS):
            d["juros_arr_fco" if (has_lease and not has_debt) else "juros_fco"] += abs(v)
        if cd.startswith("6.03."):
            if has_lease and "juros" in ds:
                d["juros_fin" if has_debt else "juros_arr_fin"] += abs(v)
            elif has_lease and v < 0 and not has_debt:
                d["principal_arr"] += abs(v)
            elif not has_lease and any(k in ds for k in _INTEREST_PAID_KWS):
                d["juros_fin"] += abs(v)
            if v < 0 and any(k in ds for k in _DIVIDEND_KWS):
                d["div_pagos"] += abs(v)
        if cd.startswith("6.02.") and v < 0 and any(k in ds for k in _CAPEX_KWS) and not any(ex in ds for ex in ("alienacao", "venda")):
            d["capex"] += abs(v)
        if v > 0 and any(k in ds for k in _DIVIDEND_KWS) and ("recebid" in ds or "recebimento" in ds):
            d["div_recebidos"] += v
    d["d_and_a"] = max(0.0, d["d_and_a"])
    return d


def parse_dre_and_dfc(
    dre_rows: list[dict[str, str]],
    dfc_rows: list[dict[str, str]],
    scope: str,
    period_label: str,
    pl_controlador_ref_mi: float = 0.0,
) -> PeriodFinancials | None:
    """Sintetiza DRE e DFC_MI de um exercício/período em R$ Milhões.

    Retorna `None` somente quando tanto `dre_rows` quanto `dfc_rows` estiverem vazios,
    preservando extração DFC-only (ex.: `controladora_individual`).
    """
    if not dre_rows and not dfc_rows:
        return None
    divisor = scale_divisor((dre_rows or dfc_rows)[0].get("ESCALA_MOEDA", "MIL"))
    dre = _extract_dre_metrics(_build_account_map(dre_rows, divisor))
    dfc_map = _build_account_map(dfc_rows, divisor)
    dfc = _extract_dfc_metrics(dfc_map)

    ebitda = dre["ebit"] + dfc["d_and_a"] if dre["ebit"] != 0.0 else 0.0
    juros_no_fco = dfc["juros_fco"] > 0.0
    fcff_comp = FCFFComponents(
        fco=dfc["fco"],
        juros_pagos=dfc["juros_fco"] if juros_no_fco else None,
        capex_projetado=dfc["capex"],
        juros_pagos_no_fco=juros_no_fco,
        aliquota_ir_csll=34.0,
    )
    fcff_com = derive_fcff(
        fco=fcff_comp.fco, capex_projetado=fcff_comp.capex_projetado,
        juros_pagos=fcff_comp.juros_pagos, juros_pagos_no_fco=fcff_comp.juros_pagos_no_fco,
        aliquota_ir_csll=fcff_comp.aliquota_ir_csll,
    )
    juros_arr = dfc["juros_arr_fco"] + dfc["juros_arr_fin"]
    # Somente saídas de arrendamento em 6.03 (Financiamento) devem ser deduzidas do fcff_com;
    # juros_arr_fco já foi descontado dentro de 6.01 (FCO).
    fcff_ex = fcff_com - (dfc["principal_arr"] + dfc["juros_arr_fin"])
    roe = round((dre["lucro_controlador"] / pl_controlador_ref_mi) * 100.0, 2) if pl_controlador_ref_mi > 0 else None

    return PeriodFinancials(
        periodo=period_label,
        escopo=scope,
        receita_liquida_mi=round(dre["receita_liq"], 2),
        resultado_bruto_mi=round(dre["res_bruto"], 2),
        ebit_mi=round(dre["ebit"], 2),
        depreciacao_amortizacao_mi=round(dfc["d_and_a"], 2),
        ebitda_contabil_aprox_mi=round(ebitda, 2),
        equivalencia_patrimonial_mi=round(dre["equiv_patr"], 2),
        resultado_financeiro_mi=round(dre["res_fin"], 2),
        despesas_financeiras_dre_mi=round(dre["desp_fin"], 2),
        ebt_mi=round(dre["ebt"], 2),
        ir_csll_mi=round(dre["ir_csll"], 2),
        lucro_liquido_consolidado_mi=round(dre["lucro_consolidado"], 2),
        lucro_liquido_controlador_mi=round(dre["lucro_controlador"], 2),
        roe_contabil_pct=roe,
        fco_reportado_mi=round(dfc["fco"], 2),
        fci_reportado_mi=round(dfc["fci"], 2),
        fcf_financiamento_mi=round(dfc["fcf_fin"], 2),
        juros_pagos_no_fco=juros_no_fco,
        juros_pagos_fco_mi=round(dfc["juros_fco"], 2),
        juros_pagos_financiamento_mi=round(dfc["juros_fin"], 2),
        juros_arrendamento_pagos_mi=round(juros_arr, 2),
        principal_arrendamento_pago_mi=round(dfc["principal_arr"], 2),
        desembolso_total_arrendamento_mi=round(dfc["principal_arr"] + juros_arr, 2),
        capex_imobilizado_intangivel_mi=round(dfc["capex"], 2),
        dividendos_jcp_pagos_mi=round(dfc["div_pagos"], 2),
        dividendos_jcp_recebidos_mi=round(dfc["div_recebidos"], 2),
        fcff_contabil_com_ifrs16_mi=round(fcff_com, 2),
        fcff_contabil_ex_ifrs16_mi=round(fcff_ex, 2),
        detalhes_dfc=[
            AccountLine(conta=cd, descricao=ds, valor_mi=round(v, 2))
            for cd, (ds, v) in sorted(dfc_map.items())
            if abs(v) >= 0.5
        ],
    )
