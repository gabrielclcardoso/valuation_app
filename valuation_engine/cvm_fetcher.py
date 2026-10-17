"""Extrator Contábil Determinístico via Portal de Dados Abertos da CVM.

Baixa e faz cache automático dos arquivos oficiais DFP e ITR (`dados.cvm.gov.br`),
extraindo séries históricas de 3 anos (DRE e DFC), Balanço Patrimonial mais recente
(Caixa, Dívida Bruta ex-IFRS 16, Passivo de Arrendamento IFRS 16, Provisões,
Passivos Regulatórios/Atuariais e Patrimônio Líquido) e Composição do Capital
(ações ON, PN e Total ex-tesouraria em milhões).
"""

import csv
import datetime
import io
import re
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "cvm_cache"

CVM_BASE_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"

# Mapeamento determinístico de prefixos de tickers da B3 para (CD_CVM, Nome de Busca)
KNOWN_TICKER_PREFIX_TO_CVM: Dict[str, Tuple[str, str]] = {
    "BBAS": ("001023", "BCO BRASIL S.A."),
    "ITUB": ("019348", "ITAU UNIBANCO HOLDING S.A."),
    "BBDC": ("000906", "BCO BRADESCO S.A."),
    "SANB": ("020532", "BCO SANTANDER (BRASIL) S.A."),
    "BPAC": ("022608", "BANCO BTG PACTUAL S.A."),
    "BRSR": ("001210", "BCO ESTADO DO RIO GRANDE DO SUL S.A."),
    "ABCB": ("020958", "BCO ABC BRASIL S.A."),
    "BMGB": ("024600", "BANCO BMG S.A."),
    "BPAN": ("022616", "BANCO PAN S.A."),
    "ITSA": ("007617", "ITAÚSA S.A."),
    "BRAP": ("018724", "BRADESPAR S.A."),
    "SIMH": ("025186", "SIMPAR S.A."),
    "CSAN": ("019836", "COSAN S.A."),
    "BBSE": ("023159", "BB SEGURIDADE PARTICIPAÇÕES S.A."),
    "CXSE": ("023795", "CAIXA SEGURIDADE PARTICIPAÇÕES S.A."),
    "PSSA": ("016659", "PORTO SEGURO S.A."),
    "IRBR": ("024180", "IRB - BRASIL RESSEGUROS S.A."),
    "SAPR": ("018627", "CIA SANEAMENTO DO PARANA - SANEPAR"),
    "SBSP": ("014443", "CIA SANEAMENTO BASICO EST SAO PAULO"),
    "CSMG": ("019445", "CIA SANEAMENTO DE MINAS GERAIS-COPASA MG"),
    "CPFE": ("018660", "CPFL ENERGIA S.A."),
    "EGIE": ("017329", "ENGIE BRASIL ENERGIA S.A."),
    "EQTL": ("020010", "EQUATORIAL S.A."),
    "ENGI": ("015253", "ENERGISA S.A."),
    "CMIG": ("002453", "CIA ENERGETICA DE MINAS GERAIS - CEMIG"),
    "CPLE": ("014311", "CIA PARANAENSE DE ENERGIA - COPEL"),
    "TAEE": ("020257", "TRANSMISSORA ALIANÇA DE ENERGIA ELÉTRICA S.A."),
    "ISAE": ("018716", "ISA ENERGIA BRASIL S.A."),
    "TRPL": ("018716", "ISA ENERGIA BRASIL S.A."),
    "AURE": ("026620", "AUREN ENERGIA S.A."),
    "ENEV": ("021237", "ENEVA S.A."),
    "NEOE": ("015539", "NEOENERGIA S.A."),
    "ALUP": ("021490", "ALUPAR INVESTIMENTO S/A"),
    "ELET": ("002437", "CENTRAIS ELET BRAS S.A. - ELETROBRAS"),
    "AXIA": ("002437", "CENTRAIS ELET BRAS S.A. - ELETROBRAS"),
    "TIMS": ("024929", "TIM S.A."),
    "VIVT": ("017671", "TELEFÔNICA BRASIL S.A."),
    "FIQE": ("026050", "UNIFIQUE TELECOMUNICAÇÕES S.A."),
    "BRST": ("025992", "BRISANET SERVICOS DE TELECOMUNICACOES S.A."),
    "DESK": ("026026", "DESKTOP S.A."),
    "RDOR": ("025380", "REDE D'OR SÃO LUIZ S.A."),
    "HAPV": ("024392", "HAPVIDA PARTICIPACOES E INVESTIMENTOS S.A."),
    "ODPV": ("020125", "ODONTOPREV S.A."),
    "QUAL": ("022497", "QUALICORP CONSULTORIA E CORRETORA DE SEGUROS S.A."),
    "FLRY": ("021881", "FLEURY S.A."),
    "MATD": ("025720", "HOSPITAL MATER DEI S.A."),
    "RADL": ("005258", "RAIA DROGASIL S.A."),
    "HYPE": ("021431", "HYPERA S.A."),
    "VALE": ("004170", "VALE S.A."),
    "PETR": ("009512", "PETROLEO BRASILEIRO S.A. PETROBRAS"),
    "PRIO": ("022187", "PRIO S.A."),
    "RECV": ("025780", "PETRORECONCAVO S.A."),
    "BRAV": ("025291", "BRAVA ENERGIA S.A."),
    "UGPA": ("018465", "ULTRAPAR PARTICIPACOES S.A."),
    "VBBR": ("024295", "VIBRA ENERGIA S.A."),
    "WEGE": ("005410", "WEG S.A."),
    "EMBR": ("020087", "EMBRAER S.A."),
    "SUZB": ("013986", "SUZANO S.A."),
    "KLBN": ("012653", "KLABIN S.A."),
    "GGBR": ("003980", "GERDAU S.A."),
    "GOAU": ("008656", "METALURGICA GERDAU S.A."),
    "CSNA": ("004030", "CIA SIDERURGICA NACIONAL"),
    "USIM": ("011592", "USINAS SID DE MINAS GERAIS S.A.-USIMINAS"),
    "JBSS": ("020575", "JBS S.A."),
    "BRFS": ("016292", "BRF S.A."),
    "BEEF": ("020931", "MINERVA S.A."),
    "ABEV": ("023264", "AMBEV S.A."),
    "LREN": ("008133", "LOJAS RENNER S.A."),
    "MGLU": ("022470", "MAGAZINE LUIZA S.A."),
    "ASAI": ("025593", "SENDAS DISTRIBUIDORA S.A."),
    "CRFB": ("024171", "ATACADÃO S.A."),
    "RENT": ("019739", "LOCALIZA RENT A CAR S.A."),
    "MOVI": ("024058", "MOVIDA PARTICIPAÇÕES S.A."),
    "VAMO": ("025518", "VAMOS LOCAÇÃO DE CAMINHÕES, MÁQUINAS E EQUIPAMENTOS S.A."),
    "RAIL": ("017450", "RUMO S.A."),
    "CCRO": ("018821", "CCR S.A."),
    "MOTV": ("018821", "MOTIVA INFRAESTRUTURA DE MOBILIDADE S.A."),
    "ECOR": ("019453", "ECORODOVIAS INFRAESTRUTURA E LOGÍSTICA S.A."),
    "STBP": ("017639", "SANTOS BRASIL PARTICIPACOES S.A."),
    "B3SA": ("021610", "B3 S.A. - BRASIL, BOLSA, BALCÃO"),
    "TOTS": ("019992", "TOTVS S.A."),
    "LWSA": ("024910", "LWSA S.A."),
    "MULT": ("020982", "MULTIPLAN - EMPREEND IMOBILIARIOS S.A."),
    "IGTI": ("026395", "IGUATEMI S.A."),
    "ALOS": ("022357", "ALLOS S.A."),
    "CYRE": ("014460", "CYRELA BRAZIL REALTY S.A.EMPREEND E PART"),
    "DIRR": ("021857", "DIRECIONAL ENGENHARIA S.A."),
    "CURY": ("025232", "CURY CONSTRUTORA E INCORPORADORA S.A."),
    "MRVE": ("020915", "MRV ENGENHARIA E PARTICIPACOES S.A."),
    "EZTC": ("020770", "EZTEC EMPREEND. E PARTICIPACOES S.A."),
}


def ensure_cvm_zip(
    doc_type: str,
    year: int,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    force_download: bool = False,
) -> Optional[Path]:
    """Garante que o arquivo ZIP da CVM (`dfp` ou `itr`) para o `year` está em cache local."""
    doc_upper = doc_type.upper()
    doc_lower = doc_type.lower()
    if doc_upper not in ("DFP", "ITR"):
        raise ValueError(f"Tipo de documento inválido para CVM: {doc_type}")

    cache_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"{doc_lower}_cia_aberta_{year}.zip"
    zip_path = cache_dir / zip_name

    if zip_path.exists() and zip_path.stat().st_size > 100 and not force_download:
        return zip_path

    url = f"{CVM_BASE_URL}/{doc_upper}/DADOS/{zip_name}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "ValuationApp-CVMFetcher/1.0"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = resp.read()
            if len(data) > 100:
                zip_path.write_bytes(data)
                return zip_path
    except (urllib.error.URLError, TimeoutError, OSError):
        if zip_path.exists() and zip_path.stat().st_size > 100:
            return zip_path
        return None
    return None


def _scale_divisor(escala: str) -> float:
    """Retorna o divisor para converter `VL_CONTA` em R$ Milhões."""
    esc = (escala or "").strip().upper()
    if esc == "MIL":
        return 1000.0
    if esc in ("UNIDADE", "UNIDADES", "REAL", "REAIS"):
        return 1_000_000.0
    return 1000.0


def _safe_float(val: Any) -> float:
    try:
        if val is None or val == "":
            return 0.0
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def resolve_cvm_company(
    ticker: str,
    zip_paths: List[Path],
    empresa_hint: str = "",
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Resolve `(cd_cvm, cnpj_cia, denom_cia)` a partir do ticker ou nome nos CSVs da CVM."""
    clean_ticker = ticker.strip().upper()
    prefix = re.sub(r"\d+$", "", clean_ticker)

    target_cd_cvm: Optional[str] = None
    search_hint = empresa_hint.strip().upper()

    if prefix in KNOWN_TICKER_PREFIX_TO_CVM:
        target_cd_cvm, default_name = KNOWN_TICKER_PREFIX_TO_CVM[prefix]
        if not search_hint:
            search_hint = default_name.upper()

    for zp in zip_paths:
        if not zp or not zp.exists():
            continue
        try:
            with zipfile.ZipFile(zp) as zf:
                meta_files = [
                    n for n in zf.namelist()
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
                    # Busca por nome ou prefixo
                    tokens = [t for t in re.split(r"\s+", search_hint or prefix) if len(t) >= 3]
                    for r in rows:
                        denom = (r.get("DENOM_CIA", "") + " " + r.get("DENOM_COMERC", "")).upper()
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


def _extract_composicao_capital(
    zp: Path,
    cnpj_cia: str,
    trimestre_itr: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Extrai a composição do capital social mais recente (ou do trimestre especificado)."""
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

            # Ordenar por DT_REFER decrescente e VERSAO decrescente
            matching.sort(
                key=lambda r: (r.get("DT_REFER", ""), int(r.get("VERSAO", "1") or 1)),
                reverse=True,
            )
            best = matching[0]

            on_total = _safe_float(best.get("QT_ACAO_ORDIN_CAP_INTEGR"))
            pn_total = _safe_float(best.get("QT_ACAO_PREF_CAP_INTEGR"))
            total_int = _safe_float(best.get("QT_ACAO_TOTAL_CAP_INTEGR"))
            on_tes = _safe_float(best.get("QT_ACAO_ORDIN_TESOURO"))
            pn_tes = _safe_float(best.get("QT_ACAO_PREF_TESOURO"))
            total_tes = _safe_float(best.get("QT_ACAO_TOTAL_TESOURO"))

            on_ex = max(0.0, on_total - on_tes)
            pn_ex = max(0.0, pn_total - pn_tes)
            total_ex = max(0.0, total_int - total_tes)

            # Algumas companhias (ex: ITSA4, CXSE3) preenchem composicao_capital em MILHARES
            # de ações em vez de UNIDADES. Nenhuma cia listada na B3 possui < 50 milhões de ações
            # totais integradas em unidades; quando 0 < total_int < 50_000_000, a escala é MILHAR.
            acoes_divisor = 1_000.0 if (0 < total_int < 50_000_000) else 1_000_000.0

            return {
                "dt_refer": best.get("DT_REFER", ""),
                "versao": int(best.get("VERSAO", "1") or 1),
                "escala_acoes_detectada": "MILHAR" if acoes_divisor == 1_000.0 else "UNIDADE",
                "acoes_on_total_mi": round(on_total / acoes_divisor, 4),
                "acoes_pn_total_mi": round(pn_total / acoes_divisor, 4),
                "acoes_total_emitidas_mi": round(total_int / acoes_divisor, 4),
                "acoes_tesouraria_mi": round(total_tes / acoes_divisor, 4),
                "acoes_on_ex_tesouraria_mi": round(on_ex / acoes_divisor, 4),
                "acoes_pn_ex_tesouraria_mi": round(pn_ex / acoes_divisor, 4),
                "acoes_ex_tesouraria_mi": round(total_ex / acoes_divisor, 4),
            }


def _read_statement_rows(
    zp: Path,
    doc_prefix: str,
    stmt: str,
    year: int,
    cd_cvm: str,
    ordem_exerc: str = "ÚLTIMO",
    dt_refer_filter: Optional[str] = None,
    preferred_scopes: Tuple[str, ...] = ("con", "ind"),
) -> Tuple[str, List[Dict[str, str]]]:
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
                    r for r in reader
                    if r.get("CD_CVM", "").zfill(6) == target_cvm
                    and r.get("ORDEM_EXERC", "") == ordem_exerc
                ]
                if dt_refer_filter:
                    rows = [r for r in rows if r.get("DT_REFER", "") == dt_refer_filter]

                if not rows:
                    continue

                # Selecionar a DT_REFER mais recente (se não filtrada) e maior VERSAO
                latest_dt = max(r.get("DT_REFER", "") for r in rows)
                rows = [r for r in rows if r.get("DT_REFER", "") == latest_dt]
                max_ver = max(int(r.get("VERSAO", "1") or 1) for r in rows)
                rows = [r for r in rows if int(r.get("VERSAO", "1") or 1) == max_ver]

                non_zero = [r for r in rows if abs(_safe_float(r.get("VL_CONTA"))) > 1e-6]
                if non_zero:
                    return (scope, rows)
    return ("", [])


def _parse_balance_sheet(
    bpa_rows: List[Dict[str, str]],
    bpp_rows: List[Dict[str, str]],
    scope: str,
    num_acoes_ex_tes_mi: float,
) -> Dict[str, Any]:
    """Sintetiza o Balanço Patrimonial (BPA + BPP) em R$ Milhões com separação exata
    de Dívida Financeira Bruta ex-IFRS 16, Passivo de Arrendamento IFRS 16, Caixa,
    Provisões (CPC 25), Passivos Regulatórios/Atuariais e Patrimônio Líquido.
    """
    if not bpa_rows and not bpp_rows:
        return {}

    sample = (bpa_rows or bpp_rows)[0]
    divisor = _scale_divisor(sample.get("ESCALA_MOEDA", "MIL"))
    dt_refer = sample.get("DT_REFER", "")
    dt_fim = sample.get("DT_FIM_EXERC", "")

    def val(row: Dict[str, str]) -> float:
        return _safe_float(row.get("VL_CONTA")) / divisor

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

    lease_matched_codes: List[str] = []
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

    divida_cp_ex_ifrs16 = max(0.0, emp_cp_total - lease_inside_emp_cp)
    divida_lp_ex_ifrs16 = max(0.0, emp_lp_total - lease_inside_emp_lp)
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

    ativo_reg_codes: List[str] = []
    for cd, (ds, v) in sorted(bpa_map.items()):
        if abs(v) <= 1e-6:
            continue
        ds_low = ds.lower()
        if any(k in ds_low for k in ("ativo financeiro setorial", "ativo regulat")):
            if any(cd.startswith(prev + ".") for prev in ativo_reg_codes):
                continue
            ativo_reg_codes.append(cd)
            ativo_regulatorio += v

    passivo_reg_codes: List[str] = []
    passivo_atuarial_codes: List[str] = []
    prov_codes: List[str] = []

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
        is_cpc25_code = (not is_bank_schema and cd in ("2.01.06.01", "2.02.04.01"))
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

    # Abertura de Provisões CPC 25 por natureza (Fiscal vs Trabalhista/Cível) para sugerir --pct-contingencia-dedutivel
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

    pct_dedutivel_cvm: Optional[float] = None
    if (prov_fiscal + prov_trab_civel) > 0:
        pct_dedutivel_cvm = round((prov_trab_civel / (prov_fiscal + prov_trab_civel)) * 100.0, 2)

    # 4. Patrimônio Líquido (Consolidado vs Atribuído ao Controlador)
    pl_consolidado = 0.0
    minorias = 0.0
    pl_controlador = 0.0

    for cd in ("2.03", "2.07", "2.08"):
        if cd in bpp_map and "patrimônio líquido" in bpp_map[cd][0].lower():
            pl_consolidado = bpp_map[cd][1]
            # Verificar se há subconta explícita de Controlador (ex: BBAS3 2.07.01) ou Não Controladores (2.03.09 / 2.07.02 / 2.08.09)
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

    # Contas detalhadas relevantes para inspeção rápida do agente
    detalhes_passivo = []
    for cd, (ds, v) in sorted(bpp_map.items()):
        if abs(v) >= 1.0 and (
            cd.startswith(("2.01.04", "2.01.05", "2.01.06", "2.02.01", "2.02.02", "2.02.04", "2.03", "2.04", "2.07", "2.08"))
        ):
            detalhes_passivo.append({"conta": cd, "descricao": ds, "valor_mi": round(v, 2)})

    return {
        "dt_refer": dt_refer,
        "dt_fim_exerc": dt_fim,
        "escopo": scope,
        "is_bank_schema": is_bank_schema,
        "caixa_e_equivalentes_mi": round(caixa_equiv, 2),
        "aplicacoes_financeiras_cp_mi": round(aplic_fin, 2),
        "caixa_total_liquidez_mi": round(caixa_total, 2),
        "divida_cp_ex_ifrs16_mi": round(divida_cp_ex_ifrs16, 2),
        "divida_lp_ex_ifrs16_mi": round(divida_lp_ex_ifrs16, 2),
        "divida_bruta_ex_ifrs16_mi": round(divida_bruta_ex_ifrs16, 2),
        "passivo_arrendamento_ifrs16_cp_mi": round(passivo_ifrs16_cp, 2),
        "passivo_arrendamento_ifrs16_lp_mi": round(passivo_ifrs16_lp, 2),
        "passivo_arrendamento_ifrs16_total_mi": round(passivo_ifrs16_total, 2),
        "divida_bruta_com_ifrs16_mi": round(divida_bruta_com_ifrs16, 2),
        "divida_liquida_ex_ifrs16_mi": round(divida_liquida_ex_ifrs16, 2),
        "divida_liquida_com_ifrs16_mi": round(divida_liquida_com_ifrs16, 2),
        "provisoes_contingencias_cpc25_mi": round(provisoes_contingencias, 2),
        "provisoes_fiscais_mi": round(prov_fiscal, 2),
        "provisoes_trabalhistas_civeis_mi": round(prov_trab_civel, 2),
        "pct_contingencia_dedutivel_cvm": pct_dedutivel_cvm,
        "passivo_atuarial_previdencia_mi": round(passivo_atuarial, 2),
        "passivo_regulatorio_bruto_mi": round(passivo_regulatorio, 2),
        "ativo_regulatorio_bruto_mi": round(ativo_regulatorio, 2),
        "passivo_regulatorio_liquido_mi": round(passivo_regulatorio - ativo_regulatorio, 2),
        "patrimonio_liquido_consolidado_mi": round(pl_consolidado, 2),
        "participacao_nao_controladores_mi": round(minorias, 2),
        "patrimonio_liquido_controlador_mi": round(pl_controlador, 2),
        "vpa_controlador_rs": vpa_controlador,
        "detalhes_passivo": detalhes_passivo,
    }


def _parse_dre_and_dfc_period(
    dre_rows: List[Dict[str, str]],
    dfc_rows: List[Dict[str, str]],
    scope: str,
    period_label: str,
    pl_controlador_ref_mi: float = 0.0,
) -> Dict[str, Any]:
    """Sintetiza DRE e DFC_MI de um exercício/período em R$ Milhões."""
    if not dre_rows and not dfc_rows:
        return {}

    sample = (dre_rows or dfc_rows)[0]
    divisor = _scale_divisor(sample.get("ESCALA_MOEDA", "MIL"))

    def val(row: Dict[str, str]) -> float:
        return _safe_float(row.get("VL_CONTA")) / divisor

    dre_map = {r["CD_CONTA"]: (r["DS_CONTA"], val(r)) for r in dre_rows}
    dfc_map = {r["CD_CONTA"]: (r["DS_CONTA"], val(r)) for r in dfc_rows}

    # --- DRE ---
    receita_liq = dre_map.get("3.01", ("", 0.0))[1]
    res_bruto = dre_map.get("3.03", ("", 0.0))[1]

    # EBIT / Resultado Antes do Resultado Financeiro e dos Tributos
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

        # Depreciação e Amortização em 6.01.01.*
        if cd.startswith("6.01.01.") and any(k in ds_low for k in ("deprecia", "amortiza")):
            d_and_a += v

        # Juros pagos dentro do FCO (6.01.*)
        if cd.startswith(("6.01.02.", "6.01.03.")) and any(
            k in ds_low for k in ("juros pagos", "encargos de dívidas", "encargos de dividas", "pagamento de juros")
        ):
            if "arrendamento" in ds_low:
                juros_arrendamento_pagos += abs(v)
            else:
                juros_pagos_fco += abs(v)

        # Juros pagos e Arrendamentos dentro do FCF Financiamento (6.03.*)
        if cd.startswith("6.03."):
            if "arrendamento" in ds_low or "leasing" in ds_low:
                if "juros" in ds_low:
                    juros_arrendamento_pagos += abs(v)
                elif v < 0:
                    principal_arrendamento_pago += abs(v)
            elif any(k in ds_low for k in ("juros pagos", "pagamentos de juros", "encargos de dívidas")):
                juros_pagos_fin += abs(v)

        # CapEx (Imobilizado, Intangível, Ativo Contratual da Concessão)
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

        # Dividendos e JCP pagos (6.03.*)
        if cd.startswith("6.03.") and v < 0 and any(
            k in ds_low for k in ("dividendo", "juros sobre o capital próprio", "juros sobre capital próprio", "jscp")
        ):
            dividendos_jcp_pagos += abs(v)

        # Dividendos e JCP recebidos (6.01.* ou 6.02.*)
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

    ebitda_contabil = ebit + d_and_a if ebit != 0.0 else 0.0

    # Cálculo determinístico do FCFF Contábil (FCO + Juros*(1-0.34) - CapEx)
    # 1. Visão com IFRS 16 na Dívida (não deduz pagamento de arrendamento do FCFF)
    juros_no_fco_flag = juros_pagos_fco > 0.0
    juros_addback_fcff = juros_pagos_fco * (1.0 - 0.34) if juros_no_fco_flag else 0.0
    fcff_com_ifrs16 = fco + juros_addback_fcff - capex_total

    # 2. Visão ex-IFRS 16 (deduz juros + principal de arrendamento pagos como OPEX/CapEx caixa)
    desembolso_arrendamento_total = principal_arrendamento_pago + juros_arrendamento_pagos
    fcff_ex_ifrs16 = fcff_com_ifrs16 - desembolso_arrendamento_total

    roe_contabil_pct = (
        round((lucro_controlador / pl_controlador_ref_mi) * 100.0, 2)
        if pl_controlador_ref_mi and pl_controlador_ref_mi > 0
        else None
    )

    detalhes_dfc = [
        {"conta": cd, "descricao": ds, "valor_mi": round(v, 2)}
        for cd, (ds, v) in sorted(dfc_map.items())
        if abs(v) >= 0.5
    ]

    return {
        "periodo": period_label,
        "escopo": scope,
        "receita_liquida_mi": round(receita_liq, 2),
        "resultado_bruto_mi": round(res_bruto, 2),
        "ebit_mi": round(ebit, 2),
        "depreciacao_amortizacao_mi": round(d_and_a, 2),
        "ebitda_contabil_aprox_mi": round(ebitda_contabil, 2),
        "equivalencia_patrimonial_mi": round(equiv_patr, 2),
        "resultado_financeiro_mi": round(res_fin, 2),
        "despesas_financeiras_dre_mi": round(desp_fin, 2),
        "ebt_mi": round(ebt, 2),
        "ir_csll_mi": round(ir_csll, 2),
        "lucro_liquido_consolidado_mi": round(lucro_consolidado, 2),
        "lucro_liquido_controlador_mi": round(lucro_controlador, 2),
        "roe_contabil_pct": roe_contabil_pct,
        "fco_reportado_mi": round(fco, 2),
        "fci_reportado_mi": round(fci, 2),
        "fcf_financiamento_mi": round(fcf_fin, 2),
        "juros_pagos_no_fco": juros_no_fco_flag,
        "juros_pagos_fco_mi": round(juros_pagos_fco, 2),
        "juros_pagos_financiamento_mi": round(juros_pagos_fin, 2),
        "juros_arrendamento_pagos_mi": round(juros_arrendamento_pagos, 2),
        "principal_arrendamento_pago_mi": round(principal_arrendamento_pago, 2),
        "desembolso_total_arrendamento_mi": round(desembolso_arrendamento_total, 2),
        "capex_imobilizado_intangivel_mi": round(capex_total, 2),
        "dividendos_jcp_pagos_mi": round(dividendos_jcp_pagos, 2),
        "dividendos_jcp_recebidos_mi": round(dividendos_jcp_recebidos, 2),
        "fcff_contabil_com_ifrs16_mi": round(fcff_com_ifrs16, 2),
        "fcff_contabil_ex_ifrs16_mi": round(fcff_ex_ifrs16, 2),
        "detalhes_dfc": detalhes_dfc,
    }


def fetch_cvm_accounting_data(
    ticker: str,
    ano_dfp: Optional[int] = None,
    ano_itr: Optional[int] = None,
    trimestre_itr: Optional[int] = None,
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> Dict[str, Any]:
    """Busca e estrutura todos os dados contábeis da CVM para o `ticker`."""
    now_year = datetime.datetime.now().year
    if ano_dfp is None:
        ano_dfp = now_year - 1
    if ano_itr is None:
        ano_itr = now_year

    # Baixar/Garantir DFP (T e T-1) e ITR (T+1 ou T)
    zp_dfp_curr = ensure_cvm_zip("DFP", ano_dfp, cache_dir=cache_dir)
    if zp_dfp_curr is None and ano_dfp == now_year - 1:
        # Fallback caso DFP de T-1 ainda não exista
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
    cap_social = None
    if zp_itr:
        cap_social = _extract_composicao_capital(zp_itr, cnpj_cia or "", trimestre_itr=trimestre_itr)
    if not cap_social and zp_dfp_curr:
        cap_social = _extract_composicao_capital(zp_dfp_curr, cnpj_cia or "")

    num_acoes_ex_tes_mi = (cap_social or {}).get("acoes_ex_tesouraria_mi", 0.0)

    # 2. Balanço Patrimonial no DFP (Ano Base T)
    scope_bp_dfp, bpa_dfp = _read_statement_rows(zp_dfp_curr, "dfp", "BPA", ano_dfp, cd_cvm, "ÚLTIMO")
    _, bpp_dfp = _read_statement_rows(zp_dfp_curr, "dfp", "BPP", ano_dfp, cd_cvm, "ÚLTIMO")
    bp_dfp_parsed = _parse_balance_sheet(bpa_dfp, bpp_dfp, scope_bp_dfp, num_acoes_ex_tes_mi)

    # 3. Balanço Patrimonial no ITR mais recente
    bp_itr_parsed: Dict[str, Any] = {}
    itr_dt_refer = None
    itr_trimestre_detectado = None
    if zp_itr:
        dt_filter = None
        if trimestre_itr is not None:
            # Mapear trimestre 1->03-31, 2->06-30, 3->09-30
            month_day = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}.get(trimestre_itr)
            if month_day:
                dt_filter = f"{ano_itr}-{month_day}"
        scope_bp_itr, bpa_itr = _read_statement_rows(
            zp_itr, "itr", "BPA", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_filter
        )
        _, bpp_itr = _read_statement_rows(
            zp_itr, "itr", "BPP", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_filter
        )
        if bpa_itr or bpp_itr:
            bp_itr_parsed = _parse_balance_sheet(bpa_itr, bpp_itr, scope_bp_itr, num_acoes_ex_tes_mi)
            itr_dt_refer = bp_itr_parsed.get("dt_refer")
            if itr_dt_refer and len(itr_dt_refer) >= 7:
                mes = int(itr_dt_refer[5:7])
                itr_trimestre_detectado = mes // 3

    # 4. Série Histórica de 3 Anos (T-2, T-1, T) de DRE e DFC
    pl_ref_dfp = bp_dfp_parsed.get("patrimonio_liquido_controlador_mi", 0.0)
    historico_anual: Dict[int, Dict[str, Any]] = {}

    # Ano T (ÚLTIMO do DFP T)
    if zp_dfp_curr:
        sc_dre_t, dre_t = _read_statement_rows(zp_dfp_curr, "dfp", "DRE", ano_dfp, cd_cvm, "ÚLTIMO")
        _, dfc_t = _read_statement_rows(zp_dfp_curr, "dfp", "DFC_MI", ano_dfp, cd_cvm, "ÚLTIMO")
        if dre_t or dfc_t:
            historico_anual[ano_dfp] = _parse_dre_and_dfc_period(
                dre_t, dfc_t, sc_dre_t, str(ano_dfp), pl_controlador_ref_mi=pl_ref_dfp
            )

        # Ano T-1 (PENÚLTIMO do DFP T — já reapresentado na mesma base comparativa!)
        sc_dre_t1, dre_t1 = _read_statement_rows(zp_dfp_curr, "dfp", "DRE", ano_dfp, cd_cvm, "PENÚLTIMO")
        _, dfc_t1 = _read_statement_rows(zp_dfp_curr, "dfp", "DFC_MI", ano_dfp, cd_cvm, "PENÚLTIMO")
        if dre_t1 or dfc_t1:
            historico_anual[ano_dfp - 1] = _parse_dre_and_dfc_period(
                dre_t1, dfc_t1, sc_dre_t1, str(ano_dfp - 1)
            )

    # Ano T-2 (PENÚLTIMO do DFP T-1)
    if zp_dfp_prev:
        sc_dre_t2, dre_t2 = _read_statement_rows(zp_dfp_prev, "dfp", "DRE", ano_dfp - 1, cd_cvm, "PENÚLTIMO")
        _, dfc_t2 = _read_statement_rows(zp_dfp_prev, "dfp", "DFC_MI", ano_dfp - 1, cd_cvm, "PENÚLTIMO")
        if dre_t2 or dfc_t2:
            historico_anual[ano_dfp - 2] = _parse_dre_and_dfc_period(
                dre_t2, dfc_t2, sc_dre_t2, str(ano_dfp - 2)
            )
        elif (ano_dfp - 1) not in historico_anual:
            sc_dre_t1_alt, dre_t1_alt = _read_statement_rows(zp_dfp_prev, "dfp", "DRE", ano_dfp - 1, cd_cvm, "ÚLTIMO")
            _, dfc_t1_alt = _read_statement_rows(zp_dfp_prev, "dfp", "DFC_MI", ano_dfp - 1, cd_cvm, "ÚLTIMO")
            if dre_t1_alt or dfc_t1_alt:
                historico_anual[ano_dfp - 1] = _parse_dre_and_dfc_period(
                    dre_t1_alt, dfc_t1_alt, sc_dre_t1_alt, str(ano_dfp - 1)
                )

    # 5. DRE e DFC do ITR (Acumulado no Ano YTD)
    itr_ytd_parsed: Dict[str, Any] = {}
    if zp_itr and itr_dt_refer:
        sc_dre_itr, dre_itr_all = _read_statement_rows(
            zp_itr, "itr", "DRE", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=itr_dt_refer
        )
        _, dfc_itr_all = _read_statement_rows(
            zp_itr, "itr", "DFC_MI", ano_itr, cd_cvm, "ÚLTIMO", dt_refer_filter=itr_dt_refer
        )
        # Filtrar YTD na DRE (DT_INI_EXERC terminando em -01-01)
        dre_itr_ytd = [r for r in dre_itr_all if r.get("DT_INI_EXERC", "").endswith("-01-01")]
        if not dre_itr_ytd:
            dre_itr_ytd = dre_itr_all
        label_itr = f"{itr_trimestre_detectado}T{str(ano_itr)[-2:]} YTD ({itr_dt_refer})"
        itr_ytd_parsed = _parse_dre_and_dfc_period(
            dre_itr_ytd,
            dfc_itr_all,
            sc_dre_itr,
            label_itr,
            pl_controlador_ref_mi=bp_itr_parsed.get("patrimonio_liquido_controlador_mi", 0.0),
        )

    # 5.5 Visão Controladora Individual (IND) para Holdings (SOTP: --divida-holding e --despesas-adm)
    controladora_ind: Dict[str, Any] = {}
    zp_for_ind = zp_itr if (zp_itr and itr_dt_refer) else zp_dfp_curr
    prefix_ind = "itr" if (zp_itr and itr_dt_refer) else "dfp"
    yr_ind = ano_itr if (zp_itr and itr_dt_refer) else ano_dfp
    dt_ind = itr_dt_refer if (zp_itr and itr_dt_refer) else None

    if zp_for_ind:
        sc_bpa_ind, bpa_ind_rows = _read_statement_rows(
            zp_for_ind, prefix_ind, "BPA", yr_ind, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_ind, preferred_scopes=("ind",)
        )
        _, bpp_ind_rows = _read_statement_rows(
            zp_for_ind, prefix_ind, "BPP", yr_ind, cd_cvm, "ÚLTIMO", dt_refer_filter=dt_ind, preferred_scopes=("ind",)
        )
        bp_ind_parsed = _parse_balance_sheet(bpa_ind_rows, bpp_ind_rows, sc_bpa_ind, num_acoes_ex_tes_mi) if bpa_ind_rows else {}

        desp_adm_ind_anual = 0.0
        div_rec_ind_anual = 0.0
        if zp_dfp_curr:
            _, dre_ind_dfp = _read_statement_rows(
                zp_dfp_curr, "dfp", "DRE", ano_dfp, cd_cvm, "ÚLTIMO", preferred_scopes=("ind",)
            )
            _, dfc_ind_dfp = _read_statement_rows(
                zp_dfp_curr, "dfp", "DFC_MI", ano_dfp, cd_cvm, "ÚLTIMO", preferred_scopes=("ind",)
            )
            if dre_ind_dfp:
                div_d = _scale_divisor(dre_ind_dfp[0].get("ESCALA_MOEDA", "MIL"))
                for r in dre_ind_dfp:
                    if r.get("CD_CONTA") == "3.04.02" or "gerais e administrativas" in r.get("DS_CONTA", "").lower():
                        desp_adm_ind_anual = abs(_safe_float(r.get("VL_CONTA")) / div_d)
                        break
            if dfc_ind_dfp:
                parsed_ind_dfc = _parse_dre_and_dfc_period(dfc_ind_dfp, dfc_ind_dfp, "ind", str(ano_dfp))
                div_rec_ind_anual = parsed_ind_dfc.get("dividendos_jcp_recebidos_mi", 0.0)

        if bp_ind_parsed:
            controladora_ind = {
                "dt_refer": bp_ind_parsed.get("dt_refer"),
                "caixa_total_liquidez_mi": bp_ind_parsed.get("caixa_total_liquidez_mi", 0.0),
                "divida_bruta_ex_ifrs16_mi": bp_ind_parsed.get("divida_bruta_ex_ifrs16_mi", 0.0),
                "divida_liquida_ex_ifrs16_mi": bp_ind_parsed.get("divida_liquida_ex_ifrs16_mi", 0.0),
                "despesas_gerais_adm_anual_dfp_mi": round(desp_adm_ind_anual, 2),
                "dividendos_jcp_recebidos_anual_dfp_mi": round(div_rec_ind_anual, 2),
            }

    # 6. Vetor histórico de FCFF e CAGR (3 anos) pronto para CLI
    anos_ord = sorted(historico_anual.keys())
    hist_fcff_com_ifrs16 = [historico_anual[y]["fcff_contabil_com_ifrs16_mi"] for y in anos_ord]
    hist_fcff_ex_ifrs16 = [historico_anual[y]["fcff_contabil_ex_ifrs16_mi"] for y in anos_ord]

    def _calc_cagr(vals: List[float]) -> Optional[float]:
        if len(vals) >= 2 and vals[0] > 0 and vals[-1] > 0:
            n = len(vals) - 1
            return round(((vals[-1] / vals[0]) ** (1.0 / n) - 1.0) * 100.0, 2)
        return None

    return {
        "ticker": ticker.strip().upper(),
        "cd_cvm": cd_cvm,
        "cnpj_cia": cnpj_cia,
        "denom_cia": denom_cia,
        "ano_base_dfp": ano_dfp,
        "ano_itr": ano_itr,
        "trimestre_itr": itr_trimestre_detectado,
        "capital_social": cap_social,
        "balanco_itr_recente": bp_itr_parsed,
        "balanco_dfp_anual": bp_dfp_parsed,
        "controladora_individual": controladora_ind,
        "historico_anual": {str(k): v for k, v in sorted(historico_anual.items())},
        "itr_acumulado_ytd": itr_ytd_parsed,
        "resumo_series_dcf": {
            "anos": anos_ord,
            "historico_fcff_com_ifrs16_mi": hist_fcff_com_ifrs16,
            "cagr_fcff_com_ifrs16_pct": _calc_cagr(hist_fcff_com_ifrs16),
            "historico_fcff_ex_ifrs16_mi": hist_fcff_ex_ifrs16,
            "cagr_fcff_ex_ifrs16_pct": _calc_cagr(hist_fcff_ex_ifrs16),
        },
    }


def format_cvm_markdown_report(data: Dict[str, Any]) -> str:
    """Formata os dados estruturados da CVM em um Dossiê Markdown pronto para a Fase 1."""
    lines: List[str] = []
    lines.append("=" * 80)
    lines.append(
        f" DOSSIÊ CONTÁBIL CVM (DADOS ABERTOS OFICIAIS) — {data['ticker']} ({data.get('denom_cia', '')})"
    )
    lines.append(
        f" Código CVM: {data['cd_cvm']} | CNPJ: {data.get('cnpj_cia', 'N/D')} | Escala Normalizada: R$ Milhões"
    )
    lines.append("=" * 80)

    # 1. Capital Social
    cap = data.get("capital_social") or {}
    lines.append("\n### 1. COMPOSIÇÃO DO CAPITAL SOCIAL (EX-TESOURARIA)")
    if cap:
        lines.append(f"- **Data de Referência**: `{cap['dt_refer']}` (Versão {cap['versao']})")
        lines.append(
            f"- **Ações ON Ex-Tesouraria**: `{cap['acoes_on_ex_tesouraria_mi']:.4f} Mi` (Emitidas: `{cap['acoes_on_total_mi']:.4f} Mi`)"
        )
        lines.append(
            f"- **Ações PN Ex-Tesouraria**: `{cap['acoes_pn_ex_tesouraria_mi']:.4f} Mi` (Emitidas: `{cap['acoes_pn_total_mi']:.4f} Mi`)"
        )
        lines.append(
            f"- **TOTAL DE AÇÕES EX-TESOURARIA (`--num-acoes`)**: **`{cap['acoes_ex_tesouraria_mi']:.4f}`** milhões (Tesouraria: `{cap['acoes_tesouraria_mi']:.4f} Mi`)"
        )
    else:
        lines.append("- *Composição do capital não localizada no arquivo CVM.*")

    # 2. Balanço Patrimonial (ITR mais recente vs DFP)
    bp_active = data.get("balanco_itr_recente") or data.get("balanco_dfp_anual") or {}
    bp_dfp = data.get("balanco_dfp_anual") or {}
    lines.append("\n### 2. BALANÇO PATRIMONIAL E ESTRUTURA DE CAPITAL (R$ Milhões)")
    if bp_active:
        lines.append(
            f"- **Data-Base Mais Recente**: `{bp_active.get('dt_refer')}` (Escopo: `{bp_active.get('escopo', '').upper()}`)"
        )
        lines.append(
            f"- **Caixa e Liquidez Imediata**: `R$ {bp_active['caixa_total_liquidez_mi']:,.2f} Mi` "
            f"(Caixa: `R$ {bp_active['caixa_e_equivalentes_mi']:,.2f} Mi` + Aplic. CP: `R$ {bp_active['aplicacoes_financeiras_cp_mi']:,.2f} Mi`)"
        )
        lines.append(
            f"- **Dívida Bruta Financeira (Ex-IFRS 16)**: `R$ {bp_active['divida_bruta_ex_ifrs16_mi']:,.2f} Mi` "
            f"(CP: `R$ {bp_active['divida_cp_ex_ifrs16_mi']:,.2f} Mi` | LP: `R$ {bp_active['divida_lp_ex_ifrs16_mi']:,.2f} Mi`)"
        )
        lines.append(
            f"- **Passivo de Arrendamento (IFRS 16)**: `R$ {bp_active['passivo_arrendamento_ifrs16_total_mi']:,.2f} Mi` "
            f"(CP: `R$ {bp_active['passivo_arrendamento_ifrs16_cp_mi']:,.2f} Mi` | LP: `R$ {bp_active['passivo_arrendamento_ifrs16_lp_mi']:,.2f} Mi`)"
        )
        lines.append(
            f"- **DÍVIDA LÍQUIDA EX-IFRS 16 (`--divida-liq` com `--ifrs16-expurgado`)**: **`R$ {bp_active['divida_liquida_ex_ifrs16_mi']:,.2f} Mi`**"
        )
        lines.append(
            f"- **DÍVIDA LÍQUIDA COM IFRS 16 (`--divida-liq` padrão)**: **`R$ {bp_active['divida_liquida_com_ifrs16_mi']:,.2f} Mi`**"
        )
        pct_ded_str = ""
        pct_ded = bp_active.get("pct_contingencia_dedutivel_cvm") or bp_dfp.get("pct_contingencia_dedutivel_cvm")
        if pct_ded is not None:
            pct_ded_str = (
                f" | **Sugestão `--pct-contingencia-dedutivel`: `{pct_ded:.2f}%`** "
                f"(Trab/Cível: `R$ {bp_active.get('provisoes_trabalhistas_civeis_mi') or bp_dfp.get('provisoes_trabalhistas_civeis_mi', 0.0):,.2f} Mi` vs "
                f"Fiscal: `R$ {bp_active.get('provisoes_fiscais_mi') or bp_dfp.get('provisoes_fiscais_mi', 0.0):,.2f} Mi`)"
            )
        lines.append(
            f"- **Provisões Fiscais, Trabalhistas e Cíveis (`--passivos-contingentes` CPC 25)**: `R$ {bp_active['provisoes_contingencias_cpc25_mi']:,.2f} Mi`{pct_ded_str}"
        )
        lines.append(
            f"- **Passivo Atuarial / Previdenciário (`--outros-passivos` líquido de IR)**: `R$ {bp_active['passivo_atuarial_previdencia_mi']:,.2f} Mi`"
        )
        lines.append(
            f"- **Passivo Regulatório / Setorial Líquido (`--passivos-regulatorios`)**: `R$ {bp_active['passivo_regulatorio_liquido_mi']:,.2f} Mi` "
            f"(Passivo: `R$ {bp_active['passivo_regulatorio_bruto_mi']:,.2f} Mi` | Ativo: `R$ {bp_active['ativo_regulatorio_bruto_mi']:,.2f} Mi`)"
        )
        lines.append(
            f"- **Patrimônio Líquido Controlador**: `R$ {bp_active['patrimonio_liquido_controlador_mi']:,.2f} Mi` "
            f"(Consolidado: `R$ {bp_active['patrimonio_liquido_consolidado_mi']:,.2f} Mi` | Minoritários: `R$ {bp_active['participacao_nao_controladores_mi']:,.2f} Mi`)"
        )
        lines.append(f"- **VPA Controlador (`--vpa`)**: **`R$ {bp_active['vpa_controlador_rs']:.4f}`**")
        if bp_dfp and bp_dfp.get("dt_refer") != bp_active.get("dt_refer"):
            lines.append(
                f"  *(Ref. DFP {bp_dfp['dt_refer']}: PL Controlador = `R$ {bp_dfp['patrimonio_liquido_controlador_mi']:,.2f} Mi`, "
                f"VPA = `R$ {bp_dfp['vpa_controlador_rs']:.4f}`, Dív. Líq. Ex-IFRS16 = `R$ {bp_dfp['divida_liquida_ex_ifrs16_mi']:,.2f} Mi`)*"
            )
        ctrl_ind = data.get("controladora_individual") or {}
        if ctrl_ind and bp_active.get("escopo") == "con":
            lines.append(
                f"- **Visão Controladora Individual (Para SOTP Holdings)**: "
                f"Dívida Líquida Holding (`--divida-holding`) = **`R$ {ctrl_ind['divida_liquida_ex_ifrs16_mi']:,.2f} Mi`** "
                f"(Bruta: `R$ {ctrl_ind['divida_bruta_ex_ifrs16_mi']:,.2f} Mi` | Caixa: `R$ {ctrl_ind['caixa_total_liquidez_mi']:,.2f} Mi`) | "
                f"Desp. Gerais & Adm. Anual (`--despesas-adm`) = `R$ {ctrl_ind['despesas_gerais_adm_anual_dfp_mi']:,.2f} Mi` | "
                f"Dividendos/JCP Recebidos Controladora = `R$ {ctrl_ind['dividendos_jcp_recebidos_anual_dfp_mi']:,.2f} Mi`"
            )

    # 3. Série Histórica DRE e DFC (3 Anos + ITR YTD)
    hist = data.get("historico_anual") or {}
    itr_ytd = data.get("itr_acumulado_ytd") or {}
    cols = list(hist.keys())
    if itr_ytd:
        cols.append(itr_ytd["periodo"])

    if cols:
        lines.append("\n### 3. SÉRIE HISTÓRICA DRE & DFC (R$ Milhões)")
        header = "| Indicador Contábil | " + " | ".join(cols) + " |"
        sep = "|---|" + "|".join(["---:" for _ in cols]) + "|"
        lines.append(header)
        lines.append(sep)

        def _row_vals(key: str) -> str:
            vals = []
            for c in hist.keys():
                v = hist[c].get(key)
                vals.append(f"{v:,.2f}" if isinstance(v, (int, float)) else "N/D")
            if itr_ytd:
                v = itr_ytd.get(key)
                vals.append(f"{v:,.2f}" if isinstance(v, (int, float)) else "N/D")
            return "| " + " | ".join(vals) + " |"

        metrics = [
            ("Receita Líquida (`3.01`)", "receita_liquida_mi"),
            ("EBIT (`3.05`)", "ebit_mi"),
            ("Depreciação & Amortização (`DFC`)", "depreciacao_amortizacao_mi"),
            ("EBITDA Contábil Aprox. (`EBIT + D&A`)", "ebitda_contabil_aprox_mi"),
            ("Equivalência Patrimonial", "equivalencia_patrimonial_mi"),
            ("Resultado Financeiro Líquido", "resultado_financeiro_mi"),
            ("Lucro Líquido Controlador", "lucro_liquido_controlador_mi"),
            ("ROE Contábil (`LL / PL Controlador` %)", "roe_contabil_pct"),
            ("Fluxo de Caixa Operacional (`FCO 6.01`)", "fco_reportado_mi"),
            ("Juros Pagos no FCO (`6.01`)", "juros_pagos_fco_mi"),
            ("Juros Pagos no Financiamento (`6.03`)", "juros_pagos_financiamento_mi"),
            ("Juros de Arrendamento Pagos (IFRS 16)", "juros_arrendamento_pagos_mi"),
            ("Principal de Arrendamento Pago (IFRS 16)", "principal_arrendamento_pago_mi"),
            ("CapEx Caixa (`Imob + Intang + Contratual`)", "capex_imobilizado_intangivel_mi"),
            ("Dividendos e JCP Pagos (`6.03`)", "dividendos_jcp_pagos_mi"),
            ("Dividendos e JCP Recebidos", "dividendos_jcp_recebidos_mi"),
            ("**FCFF Contábil (Com IFRS 16 na Dívida)**", "fcff_contabil_com_ifrs16_mi"),
            ("**FCFF Contábil (Ex-IFRS 16 / Lease Deduzido)**", "fcff_contabil_ex_ifrs16_mi"),
        ]
        for label, k in metrics:
            lines.append(f"| {label} {_row_vals(k)}")

    res_dcf = data.get("resumo_series_dcf") or {}
    if res_dcf.get("anos"):
        lines.append("\n### 4. VETORES HISTÓRICOS PRONTOS PARA O CLI (`--historico-fcf` e `--cagr-historico`)")
        f_com = " ".join(f"{v:.2f}" for v in res_dcf["historico_fcff_com_ifrs16_mi"])
        f_ex = " ".join(f"{v:.2f}" for v in res_dcf["historico_fcff_ex_ifrs16_mi"])
        lines.append(
            f"- **Padrão (Com IFRS 16 na Dívida)**: `--historico-fcf {f_com}` | `--cagr-historico {res_dcf.get('cagr_fcff_com_ifrs16_pct')}`"
        )
        lines.append(
            f"- **Telecom/Varejo (`--ifrs16-expurgado`)**: `--historico-fcf {f_ex}` | `--cagr-historico {res_dcf.get('cagr_fcff_ex_ifrs16_pct')}`"
        )

    return "\n".join(lines)
