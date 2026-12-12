"""Parsers contábeis puros (zero I/O) para demonstrações CVM em R$ Milhões."""

from typing import Literal

from valuation_engine.ingestion.cvm_reader import safe_float, scale_divisor
from valuation_engine.schemas.ingestion import (
    AccountLine,
    BalanceSheetSnapshot,
    CapitalStructure,
    PeriodFinancials,
)
from valuation_engine.schemas.inputs import FCFFComponents
from valuation_engine.steps.normalization import derive_fcff


def parse_capital_structure(best_row: dict[str, str] | None) -> CapitalStructure | None:
    """Converte a linha selecionada de `composicao_capital` em `CapitalStructure`."""
    if not best_row:
        return None

    on_total = safe_float(best_row.get("QT_ACAO_ORDIN_CAP_INTEGR"))
    pn_total = safe_float(best_row.get("QT_ACAO_PREF_CAP_INTEGR"))
    total_int = safe_float(best_row.get("QT_ACAO_TOTAL_CAP_INTEGR"))
    on_tes = safe_float(best_row.get("QT_ACAO_ORDIN_TESOURO"))
    pn_tes = safe_float(best_row.get("QT_ACAO_PREF_TESOURO"))
    total_tes = safe_float(best_row.get("QT_ACAO_TOTAL_TESOURO"))

    on_ex = max(0.0, on_total - on_tes)
    pn_ex = max(0.0, pn_total - pn_tes)
    total_ex = max(0.0, total_int - total_tes)

    # Algumas companhias (ex: ITSA4, CXSE3) preenchem composicao_capital em MILHARES
    # de ações em vez de UNIDADES. Nenhuma cia listada na B3 possui < 50 milhões de ações
    # totais integradas em unidades; quando 0 < total_int < 50_000_000, a escala é MILHAR.
    acoes_divisor = 1_000.0 if (0 < total_int < 50_000_000) else 1_000_000.0
    escala_detectada: Literal["MILHAR", "UNIDADE"] = (
        "MILHAR" if acoes_divisor == 1_000.0 else "UNIDADE"
    )

    return CapitalStructure(
        dt_refer=best_row.get("DT_REFER", ""),
        versao=int(best_row.get("VERSAO", "1") or 1),
        escala_acoes_detectada=escala_detectada,
        acoes_on_total_mi=round(on_total / acoes_divisor, 4),
        acoes_pn_total_mi=round(pn_total / acoes_divisor, 4),
        acoes_total_emitidas_mi=round(total_int / acoes_divisor, 4),
        acoes_tesouraria_mi=round(total_tes / acoes_divisor, 4),
        acoes_on_ex_tesouraria_mi=round(on_ex / acoes_divisor, 4),
        acoes_pn_ex_tesouraria_mi=round(pn_ex / acoes_divisor, 4),
        acoes_ex_tesouraria_mi=round(total_ex / acoes_divisor, 4),
    )


def parse_balance_sheet(
    bpa_rows: list[dict[str, str]],
    bpp_rows: list[dict[str, str]],
    scope: str,
    num_acoes_ex_tes_mi: float,
) -> BalanceSheetSnapshot | None:
    """Sintetiza o Balanço Patrimonial (BPA + BPP) em R$ Milhões com separação exata
    de Dívida Financeira Bruta ex-IFRS 16, Passivo de Arrendamento IFRS 16, Caixa,
    Provisões (CPC 25), Passivos Regulatórios/Atuariais e Patrimônio Líquido.
    """
    if not bpa_rows and not bpp_rows:
        return None

    sample = (bpa_rows or bpp_rows)[0]
    divisor = scale_divisor(sample.get("ESCALA_MOEDA", "MIL"))
    dt_refer = sample.get("DT_REFER", "")
    dt_fim = sample.get("DT_FIM_EXERC", "")

    def val(row: dict[str, str]) -> float:
        return safe_float(row.get("VL_CONTA")) / divisor

    bpa_map = {r["CD_CONTA"]: (r["DS_CONTA"], val(r)) for r in bpa_rows}
    bpp_map = {r["CD_CONTA"]: (r["DS_CONTA"], val(r)) for r in bpp_rows}

    # Detectar se é plano contábil de Bancos (Cosif/IFRS Bancário: 1.01 = Caixa, 1.02 = Ativos Financeiros)
    is_bank_schema = False
    if "1.01" in bpa_map and "caixa" in bpa_map["1.01"][0].lower():
        is_bank_schema = True

    # 1. Caixa e Equivalentes + Aplicações Financeiras de Liquidez (Circulante)
    if is_bank_schema:
        caixa_equiv = bpa_map.get("1.01", ("", 0.0))[1]
        aplic_fin = 0.0
    else:
        caixa_equiv = bpa_map.get("1.01.01", ("", 0.0))[1]
        aplic_fin = bpa_map.get("1.01.02", ("", 0.0))[1]
    caixa_total = caixa_equiv + aplic_fin

    # 2. Dívida Bruta e Passivos de Arrendamento (IFRS 16)
    emp_cp_total = bpp_map.get("2.01.04", ("", 0.0))[1] if not is_bank_schema else 0.0
    emp_lp_total = bpp_map.get("2.02.01", ("", 0.0))[1] if not is_bank_schema else 0.0

    lease_inside_emp_cp = 0.0
    lease_inside_emp_lp = 0.0
    lease_outside_emp_cp = 0.0
    lease_outside_emp_lp = 0.0

    lease_matched_codes: list[str] = []
    for cd, (ds, v) in sorted(bpp_map.items()):
        if abs(v) <= 1e-6:
            continue
        ds_low = ds.lower()
        if "arrendamento" in ds_low or "leasing" in ds_low:
            if any(cd.startswith(prev + ".") for prev in lease_matched_codes):
                continue
            lease_matched_codes.append(cd)
            if cd.startswith("2.01.04."):
                lease_inside_emp_cp += v
            elif cd.startswith("2.02.01."):
                lease_inside_emp_lp += v
            elif cd.startswith("2.01."):
                lease_outside_emp_cp += v
            elif cd.startswith("2.02."):
                lease_outside_emp_lp += v

    rel_party_cp = 0.0
    rel_party_lp = 0.0
    rel_party_prefixes: list[str] = []
    deriv_liab_cp = 0.0
    deriv_liab_lp = 0.0
    deriv_asset_cp = 0.0
    deriv_asset_lp = 0.0

    if not is_bank_schema:
        for rp_code, is_cp in (("2.01.05.01", True), ("2.02.02.01", False)):
            if rp_code in bpp_map and rp_code not in lease_matched_codes:
                rp_ds, rp_v = bpp_map[rp_code]
                rp_ds_low = rp_ds.lower()
                if (
                    "partes relacionadas" in rp_ds_low
                    and "arrendamento" not in rp_ds_low
                    and "leasing" not in rp_ds_low
                ):
                    rel_party_prefixes.append(rp_code + ".")
                    if is_cp:
                        rel_party_cp += rp_v
                    else:
                        rel_party_lp += rp_v

        deriv_liab_codes: list[str] = []
        for cd, (ds, v) in sorted(bpp_map.items()):
            if abs(v) <= 1e-6:
                continue
            if cd.startswith(("2.03", "2.01.04.", "2.02.01.")):
                continue
            if rel_party_prefixes and cd.startswith(tuple(rel_party_prefixes)):
                continue
            ds_low = ds.lower()
            if "derivativ" not in ds_low:
                continue
            if "arrendamento" in ds_low or "leasing" in ds_low:
                continue
            if "trading" in ds_low and "hedge" not in ds_low:
                continue
            if any(cd.startswith(prev + ".") for prev in deriv_liab_codes):
                continue
            deriv_liab_codes.append(cd)
            if cd.startswith("2.01."):
                deriv_liab_cp += v
            elif cd.startswith("2.02."):
                deriv_liab_lp += v

        deriv_asset_codes: list[str] = []
        for cd, (ds, v) in sorted(bpa_map.items()):
            if abs(v) <= 1e-6:
                continue
            if cd.startswith(("1.01.01", "1.01.02")):
                continue
            ds_low = ds.lower()
            if "derivativ" not in ds_low:
                continue
            if "arrendamento" in ds_low or "leasing" in ds_low:
                continue
            if "trading" in ds_low and "hedge" not in ds_low:
                continue
            if any(cd.startswith(prev + ".") for prev in deriv_asset_codes):
                continue
            deriv_asset_codes.append(cd)
            if cd.startswith("1.01."):
                deriv_asset_cp += v
            elif cd.startswith("1.02."):
                deriv_asset_lp += v

    deriv_net_cp = deriv_liab_cp - deriv_asset_cp
    deriv_net_lp = deriv_liab_lp - deriv_asset_lp

    divida_cp_ex_ifrs16 = max(0.0, emp_cp_total - lease_inside_emp_cp) + rel_party_cp + deriv_net_cp
    divida_lp_ex_ifrs16 = max(0.0, emp_lp_total - lease_inside_emp_lp) + rel_party_lp + deriv_net_lp
    divida_bruta_ex_ifrs16 = divida_cp_ex_ifrs16 + divida_lp_ex_ifrs16

    passivo_ifrs16_cp = lease_inside_emp_cp + lease_outside_emp_cp
    passivo_ifrs16_lp = lease_inside_emp_lp + lease_outside_emp_lp
    passivo_ifrs16_total = passivo_ifrs16_cp + passivo_ifrs16_lp

    divida_bruta_com_ifrs16 = divida_bruta_ex_ifrs16 + passivo_ifrs16_total
    divida_liquida_ex_ifrs16 = divida_bruta_ex_ifrs16 - caixa_total
    divida_liquida_com_ifrs16 = divida_bruta_com_ifrs16 - caixa_total

    # 3. Provisões Fiscais, Trabalhistas, Cíveis (CPC 25), Passivo Atuarial e Passivo Regulatório
    provisoes_contingencias = 0.0
    passivo_atuarial = 0.0
    passivo_regulatorio = 0.0
    ativo_regulatorio = 0.0

    ativo_reg_codes: list[str] = []
    for cd, (ds, v) in sorted(bpa_map.items()):
        if abs(v) <= 1e-6:
            continue
        ds_low = ds.lower()
        if any(k in ds_low for k in ("ativo financeiro setorial", "ativo regulat")):
            if any(cd.startswith(prev + ".") for prev in ativo_reg_codes):
                continue
            ativo_reg_codes.append(cd)
            ativo_regulatorio += v

    passivo_reg_codes: list[str] = []
    passivo_atuarial_codes: list[str] = []
    prov_codes: list[str] = []

    for cd, (ds, v) in sorted(bpp_map.items()):
        if abs(v) <= 1e-6:
            continue
        # Nunca varrer dentro do Patrimônio Líquido (2.03 em cias normais, 2.07/2.08 em bancos)
        if not is_bank_schema and cd.startswith("2.03"):
            continue
        if is_bank_schema and cd.startswith(("2.07", "2.08")):
            continue

        ds_low = ds.lower()
        # Passivo Regulatório / Setorial
        if any(
            k in ds_low
            for k in (
                "passivo regulat",
                "passivo financeiro setorial",
                "devolução consumidores",
                "devolucao consumidores",
            )
        ):
            if not any(cd.startswith(prev + ".") for prev in passivo_reg_codes):
                passivo_reg_codes.append(cd)
                passivo_regulatorio += v
            continue

        # Passivo Atuarial / Previdenciário / Benefícios Pós-Emprego
        if any(
            k in ds_low
            for k in (
                "aposentadoria e assistência médica",
                "aposentadoria e assistencia medica",
                "entidade de previdência privada",
                "entidade de previdencia privada",
                "benefícios a empregados",
                "beneficios a empregados",
                "benefícios pós-emprego",
            )
        ):
            if not any(cd.startswith(prev + ".") for prev in passivo_atuarial_codes):
                passivo_atuarial_codes.append(cd)
                passivo_atuarial += v
            continue

        # Provisões Fiscais, Trabalhistas e Cíveis (CPC 25)
        is_cpc25_code = not is_bank_schema and cd in ("2.01.06.01", "2.02.04.01")
        is_cpc25_desc = any(
            k in ds_low
            for k in (
                "provisões fiscais",
                "provisões trabalhistas",
                "provisões cíveis",
                "provisões trabalhistas, fiscais e cíveis",
                "provisoes fiscais",
                "provisoes trabalhistas",
            )
        )
        if is_cpc25_code or is_cpc25_desc:
            if not any(cd.startswith(prev + ".") for prev in prov_codes):
                prov_codes.append(cd)
                provisoes_contingencias += v

    # Caso a empresa tenha Provisões em 2.02.04.02.05 sem detalhar em 2.02.04.01 (ex: SAPR4)
    if provisoes_contingencias == 0.0 and not is_bank_schema:
        for cd, (ds, v) in sorted(bpp_map.items()):
            if cd.startswith(("2.01.06.", "2.02.04.")) and cd not in ("2.01.06.02", "2.02.04.02"):
                ds_low = ds.lower()
                if "desmobiliza" in ds_low or "pessoal" in ds_low:
                    continue
                if not any(cd.startswith(prev + ".") for prev in passivo_atuarial_codes + prov_codes):
                    prov_codes.append(cd)
                    provisoes_contingencias += v

    # Evitar dupla contagem caso Passivo Atuarial ou Regulatório seja filho de um cabeçalho CPC 25 já somado
    for sub_cd in dict.fromkeys(passivo_atuarial_codes + passivo_reg_codes):
        if any(sub_cd.startswith(prov_cd + ".") for prov_cd in prov_codes):
            provisoes_contingencias -= bpp_map[sub_cd][1]
    provisoes_contingencias = max(0.0, provisoes_contingencias)

    # Abertura de Provisões CPC 25 por natureza (Fiscal vs Trabalhista/Cível)
    prov_fiscal = 0.0
    prov_trab_civel = 0.0
    for cd, (ds, v) in sorted(bpp_map.items()):
        if abs(v) <= 1e-6:
            continue
        if cd.startswith(("2.01.06.01.", "2.02.04.01.")):
            ds_low = ds.lower()
            if "fisca" in ds_low or "tribut" in ds_low:
                prov_fiscal += v
            elif any(k in ds_low for k in ("trabalhist", "cíveis", "civeis", "outros riscos", "previdenci")):
                prov_trab_civel += v

    pct_dedutivel_cvm: float | None = None
    if (prov_fiscal + prov_trab_civel) > 0:
        pct_dedutivel_cvm = round((prov_trab_civel / (prov_fiscal + prov_trab_civel)) * 100.0, 2)

    # 4. Patrimônio Líquido (Consolidado vs Atribuído ao Controlador)
    pl_consolidado = 0.0
    minorias = 0.0
    pl_controlador = 0.0

    for cd in ("2.03", "2.07", "2.08"):
        if cd in bpp_map and "patrimônio líquido" in bpp_map[cd][0].lower():
            pl_consolidado = bpp_map[cd][1]
            for sub_cd, (sub_ds, sub_v) in bpp_map.items():
                if sub_cd.startswith(cd + "."):
                    s_low = sub_ds.lower()
                    if "atribuído ao controlador" in s_low or "atribuido ao controlador" in s_low:
                        pl_controlador = sub_v
                    elif "não controladores" in s_low or "nao controladores" in s_low:
                        minorias = sub_v
            if pl_controlador == 0.0:
                pl_controlador = pl_consolidado - minorias
            break

    vpa_controlador = (
        round(pl_controlador / num_acoes_ex_tes_mi, 4)
        if num_acoes_ex_tes_mi and num_acoes_ex_tes_mi > 0
        else 0.0
    )

    detalhes_passivo = [
        AccountLine(conta=cd, descricao=ds, valor_mi=round(v, 2))
        for cd, (ds, v) in sorted(bpp_map.items())
        if abs(v) >= 1.0
        and cd.startswith(
            ("2.01.04", "2.01.05", "2.01.06", "2.02.01", "2.02.02", "2.02.04", "2.03", "2.04", "2.07", "2.08")
        )
    ]

    return BalanceSheetSnapshot(
        dt_refer=dt_refer,
        dt_fim_exerc=dt_fim,
        escopo=scope,
        is_bank_schema=is_bank_schema,
        caixa_e_equivalentes_mi=round(caixa_equiv, 2),
        aplicacoes_financeiras_cp_mi=round(aplic_fin, 2),
        caixa_total_liquidez_mi=round(caixa_total, 2),
        divida_cp_ex_ifrs16_mi=round(divida_cp_ex_ifrs16, 2),
        divida_lp_ex_ifrs16_mi=round(divida_lp_ex_ifrs16, 2),
        divida_bruta_ex_ifrs16_mi=round(divida_bruta_ex_ifrs16, 2),
        passivo_arrendamento_ifrs16_cp_mi=round(passivo_ifrs16_cp, 2),
        passivo_arrendamento_ifrs16_lp_mi=round(passivo_ifrs16_lp, 2),
        passivo_arrendamento_ifrs16_total_mi=round(passivo_ifrs16_total, 2),
        divida_bruta_com_ifrs16_mi=round(divida_bruta_com_ifrs16, 2),
        divida_liquida_ex_ifrs16_mi=round(divida_liquida_ex_ifrs16, 2),
        divida_liquida_com_ifrs16_mi=round(divida_liquida_com_ifrs16, 2),
        provisoes_contingencias_cpc25_mi=round(provisoes_contingencias, 2),
        provisoes_fiscais_mi=round(prov_fiscal, 2),
        provisoes_trabalhistas_civeis_mi=round(prov_trab_civel, 2),
        pct_contingencia_dedutivel_cvm=pct_dedutivel_cvm,
        passivo_atuarial_previdencia_mi=round(passivo_atuarial, 2),
        passivo_regulatorio_bruto_mi=round(passivo_regulatorio, 2),
        ativo_regulatorio_bruto_mi=round(ativo_regulatorio, 2),
        passivo_regulatorio_liquido_mi=round(passivo_regulatorio - ativo_regulatorio, 2),
        patrimonio_liquido_consolidado_mi=round(pl_consolidado, 2),
        participacao_nao_controladores_mi=round(minorias, 2),
        patrimonio_liquido_controlador_mi=round(pl_controlador, 2),
        vpa_controlador_rs=vpa_controlador,
        detalhes_passivo=detalhes_passivo,
    )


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

    sample = (dre_rows or dfc_rows)[0]
    divisor = scale_divisor(sample.get("ESCALA_MOEDA", "MIL"))

    def val(row: dict[str, str]) -> float:
        return safe_float(row.get("VL_CONTA")) / divisor

    dre_map = {r["CD_CONTA"]: (r["DS_CONTA"], val(r)) for r in dre_rows}
    dfc_map = {r["CD_CONTA"]: (r["DS_CONTA"], val(r)) for r in dfc_rows}

    # --- DRE ---
    receita_liq = dre_map.get("3.01", ("", 0.0))[1]
    res_bruto = dre_map.get("3.03", ("", 0.0))[1]

    ebit = 0.0
    res_fin = 0.0
    desp_fin = 0.0
    equiv_patr = 0.0
    ebt = 0.0
    ir_csll = 0.0
    lucro_consolidado = 0.0
    lucro_controlador = 0.0

    for cd, (ds, v) in sorted(dre_map.items()):
        ds_low = ds.lower()
        if "antes do resultado financeiro e dos tributos" in ds_low:
            ebit = v
        elif cd == "3.06" and "resultado financeiro" in ds_low:
            res_fin = v
        elif cd == "3.08" and "resultado financeiro" in ds_low:
            res_fin = v
        elif "despesas financeiras" in ds_low and len(cd) <= 7:
            desp_fin = v
        elif "equivalência patrimonial" in ds_low or "equivalencia patrimonial" in ds_low:
            if len(cd) <= 7:
                equiv_patr = v
        elif "antes dos tributos sobre o lucro" in ds_low:
            ebt = v
        elif "imposto de renda e contribuição social" in ds_low and len(cd) <= 4:
            ir_csll = v
        elif ("consolidado do período" in ds_low or "lucro/prejuízo do período" in ds_low) and len(cd) <= 4:
            lucro_consolidado = v
        elif "empresa controladora" in ds_low and cd.startswith(("3.09", "3.11", "3.13")):
            lucro_controlador = v

    if lucro_controlador == 0.0:
        lucro_controlador = lucro_consolidado
    if ebit == 0.0:
        ebit = ebt - res_fin

    # --- DFC ---
    fco = dfc_map.get("6.01", ("", 0.0))[1]
    fci = dfc_map.get("6.02", ("", 0.0))[1]
    fcf_fin = dfc_map.get("6.03", ("", 0.0))[1]

    d_and_a = 0.0
    juros_pagos_fco = 0.0
    juros_pagos_fin = 0.0
    juros_arrendamento_pagos = 0.0
    principal_arrendamento_pago = 0.0
    capex_total = 0.0
    dividendos_jcp_pagos = 0.0
    dividendos_jcp_recebidos = 0.0

    for cd, (ds, v) in sorted(dfc_map.items()):
        if abs(v) <= 1e-6:
            continue
        ds_low = ds.lower()

        if (
            cd.startswith("6.01.01.")
            and any(k in ds_low for k in ("deprecia", "amortizaç", "amortizac"))
            and not any(ex in ds_low for ex in ("custo amortizado", "receitas amortizadas", "a amortizar"))
        ):
            d_and_a += v

        if cd.startswith(("6.01.02.", "6.01.03.")) and any(
            k in ds_low for k in ("juros pagos", "encargos de dívidas", "encargos de dividas", "pagamento de juros")
        ):
            if "arrendamento" in ds_low:
                juros_arrendamento_pagos += abs(v)
            else:
                juros_pagos_fco += abs(v)

        if cd.startswith("6.03."):
            if "arrendamento" in ds_low or "leasing" in ds_low:
                if "juros" in ds_low:
                    juros_arrendamento_pagos += abs(v)
                elif v < 0:
                    principal_arrendamento_pago += abs(v)
            elif any(k in ds_low for k in ("juros pagos", "pagamentos de juros", "encargos de dívidas")):
                juros_pagos_fin += abs(v)

        if cd.startswith("6.02.") and v < 0:
            if any(
                k in ds_low
                for k in (
                    "imobilizado",
                    "intangível",
                    "intangivel",
                    "ativo contratual",
                    "ativos biológicos",
                    "ativos biologicos",
                )
            ) and not any(k in ds_low for k in ("alienação", "alienacao", "venda")):
                capex_total += abs(v)

        if cd.startswith("6.03.") and v < 0 and any(
            k in ds_low for k in ("dividendo", "juros sobre o capital próprio", "juros sobre capital próprio", "jscp")
        ):
            dividendos_jcp_pagos += abs(v)

        if v > 0 and any(
            k in ds_low
            for k in (
                "dividendos recebidos",
                "recebimento de dividendos",
                "juros sobre o capital próprio recebidos",
                "juros sobre capital próprio recebidos",
                "recebimento de juros sobre capital próprio",
                "dividendos e juros sobre o capital próprio recebidos",
                "juros sobre o capital próprio e dividendos recebidos",
            )
        ):
            dividendos_jcp_recebidos += v

    ebitda_contabil = ebit + max(0.0, d_and_a) if ebit != 0.0 else 0.0

    # Cálculo determinístico do FCFF Contábil via steps.normalization.derive_fcff (CPC 03)
    juros_no_fco_flag = juros_pagos_fco > 0.0
    fcff_comp = FCFFComponents(
        fco=fco,
        juros_pagos=juros_pagos_fco if juros_no_fco_flag else None,
        capex_projetado=capex_total,
        juros_pagos_no_fco=juros_no_fco_flag,
        aliquota_ir_csll=34.0,
    )
    fcff_com_ifrs16 = derive_fcff(
        fco=fcff_comp.fco,
        capex_projetado=fcff_comp.capex_projetado,
        juros_pagos=fcff_comp.juros_pagos,
        juros_pagos_no_fco=fcff_comp.juros_pagos_no_fco,
        aliquota_ir_csll=fcff_comp.aliquota_ir_csll,
    )

    desembolso_arrendamento_total = principal_arrendamento_pago + juros_arrendamento_pagos
    fcff_ex_ifrs16 = fcff_com_ifrs16 - desembolso_arrendamento_total

    roe_contabil_pct = (
        round((lucro_controlador / pl_controlador_ref_mi) * 100.0, 2)
        if pl_controlador_ref_mi and pl_controlador_ref_mi > 0
        else None
    )

    detalhes_dfc = [
        AccountLine(conta=cd, descricao=ds, valor_mi=round(v, 2))
        for cd, (ds, v) in sorted(dfc_map.items())
        if abs(v) >= 0.5
    ]

    return PeriodFinancials(
        periodo=period_label,
        escopo=scope,
        receita_liquida_mi=round(receita_liq, 2),
        resultado_bruto_mi=round(res_bruto, 2),
        ebit_mi=round(ebit, 2),
        depreciacao_amortizacao_mi=round(d_and_a, 2),
        ebitda_contabil_aprox_mi=round(ebitda_contabil, 2),
        equivalencia_patrimonial_mi=round(equiv_patr, 2),
        resultado_financeiro_mi=round(res_fin, 2),
        despesas_financeiras_dre_mi=round(desp_fin, 2),
        ebt_mi=round(ebt, 2),
        ir_csll_mi=round(ir_csll, 2),
        lucro_liquido_consolidado_mi=round(lucro_consolidado, 2),
        lucro_liquido_controlador_mi=round(lucro_controlador, 2),
        roe_contabil_pct=roe_contabil_pct,
        fco_reportado_mi=round(fco, 2),
        fci_reportado_mi=round(fci, 2),
        fcf_financiamento_mi=round(fcf_fin, 2),
        juros_pagos_no_fco=juros_no_fco_flag,
        juros_pagos_fco_mi=round(juros_pagos_fco, 2),
        juros_pagos_financiamento_mi=round(juros_pagos_fin, 2),
        juros_arrendamento_pagos_mi=round(juros_arrendamento_pagos, 2),
        principal_arrendamento_pago_mi=round(principal_arrendamento_pago, 2),
        desembolso_total_arrendamento_mi=round(desembolso_arrendamento_total, 2),
        capex_imobilizado_intangivel_mi=round(capex_total, 2),
        dividendos_jcp_pagos_mi=round(dividendos_jcp_pagos, 2),
        dividendos_jcp_recebidos_mi=round(dividendos_jcp_recebidos, 2),
        fcff_contabil_com_ifrs16_mi=round(fcff_com_ifrs16, 2),
        fcff_contabil_ex_ifrs16_mi=round(fcff_ex_ifrs16, 2),
        detalhes_dfc=detalhes_dfc,
    )
