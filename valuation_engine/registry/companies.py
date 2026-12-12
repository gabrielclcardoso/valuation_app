"""Registro único de companhias da B3, aliases de PDF e perfis de risco setorial (SSOT)."""

import re

from pydantic import BaseModel, ConfigDict, Field

from valuation_engine.schemas.common import ModelType


class CompanyProfile(BaseModel):
    model_config = ConfigDict()

    prefix: str
    cd_cvm: str | None = None
    denom_cia: str
    default_model: ModelType
    pdf_aliases: list[str] = Field(default_factory=list)
    sector_key: str | None = None


class SectorRiskProfile(BaseModel):
    model_config = ConfigDict()

    sector_key: str
    label: str
    beta: float
    state_spread_pct: float


SECTOR_RISK_PROFILES: dict[str, SectorRiskProfile] = {
    "seguradora_privada": SectorRiskProfile(
        sector_key="seguradora_privada",
        label="Seguradoras & Bancassurance Privadas",
        beta=0.40,
        state_spread_pct=0.0,
    ),
    "seguradora_estatal": SectorRiskProfile(
        sector_key="seguradora_estatal",
        label="Seguradoras & Bancassurance Estatais",
        beta=0.40,
        state_spread_pct=1.0,
    ),
    "concessao_privada": SectorRiskProfile(
        sector_key="concessao_privada",
        label="Concessões de Energia e Saneamento Privadas",
        beta=0.50,
        state_spread_pct=0.0,
    ),
    "concessao_estatal": SectorRiskProfile(
        sector_key="concessao_estatal",
        label="Concessões de Saneamento e Energia Estatais",
        beta=0.50,
        state_spread_pct=1.0,
    ),
    "telecom_privada": SectorRiskProfile(
        sector_key="telecom_privada",
        label="Telecomunicações Privadas (Oligopólio Maduro)",
        beta=0.65,
        state_spread_pct=0.0,
    ),
    "banco_privado": SectorRiskProfile(
        sector_key="banco_privado",
        label="Bancos Comerciais Privados",
        beta=0.75,
        state_spread_pct=0.0,
    ),
    "banco_estatal": SectorRiskProfile(
        sector_key="banco_estatal",
        label="Bancos Comerciais Estatais",
        beta=0.75,
        state_spread_pct=1.0,
    ),
    "industria_varejo": SectorRiskProfile(
        sector_key="industria_varejo",
        label="Indústria de Bens de Capital e Varejo",
        beta=1.00,
        state_spread_pct=0.0,
    ),
}


PDF_ALIAS_STOP_WORDS: frozenset[str] = frozenset(
    {
        "cia",
        "companhia",
        "s.a.",
        "s/a",
        "sa",
        "participacoes",
        "participações",
        "holding",
        "brasil",
        "brasileira",
        "nacional",
        "estado",
        "gerais",
        "servicos",
        "serviços",
        "energia",
        "saneamento",
        "telecomunicacoes",
        "telecomunicações",
        "seguridade",
        "banco",
        "seguros",
        "previdencia",
        "previdência",
        "caixa",
    }
)


def _c(
    prefix: str,
    cd_cvm: str | None,
    denom_cia: str,
    default_model: ModelType,
    pdf_aliases: list[str] | None = None,
    sector_key: str | None = None,
) -> tuple[str, CompanyProfile]:
    return (
        prefix,
        CompanyProfile(
            prefix=prefix,
            cd_cvm=cd_cvm,
            denom_cia=denom_cia,
            default_model=default_model,
            pdf_aliases=pdf_aliases or [],
            sector_key=sector_key,
        ),
    )


COMPANY_REGISTRY: dict[str, CompanyProfile] = dict(
    [
        # ── Bancos ────────────────────────────────────────────────────────────
        _c("BBAS", "001023", "BCO BRASIL S.A.", "gordon_ddm", ["bbas", "banco do brasil"], "banco_estatal"),
        _c("ITUB", "019348", "ITAU UNIBANCO HOLDING S.A.", "gordon_ddm", ["itub", "itau unibanco", "itaú unibanco", "itau ", "itaú "], "banco_privado"),
        _c("BBDC", "000906", "BCO BRADESCO S.A.", "gordon_ddm", sector_key="banco_privado"),
        _c("SANB", "020532", "BCO SANTANDER (BRASIL) S.A.", "gordon_ddm", sector_key="banco_privado"),
        _c("BPAC", "022608", "BANCO BTG PACTUAL S.A.", "gordon_ddm", sector_key="banco_privado"),
        _c("BRSR", "001210", "BCO ESTADO DO RIO GRANDE DO SUL S.A.", "gordon_ddm", sector_key="banco_estatal"),
        _c("ABCB", "020958", "BCO ABC BRASIL S.A.", "gordon_ddm", sector_key="banco_privado"),
        _c("BMGB", "024600", "BANCO BMG S.A.", "gordon_ddm", sector_key="banco_privado"),
        _c("BPAN", "022616", "BANCO PAN S.A.", "gordon_ddm", sector_key="banco_privado"),
        # ── Holdings ──────────────────────────────────────────────────────────
        _c("ITSA", "007617", "ITAÚSA S.A.", "sotp_holding", ["itsa", "itausa", "itaúsa"]),
        _c("BRAP", "018724", "BRADESPAR S.A.", "sotp_holding"),
        _c("SIMH", "025186", "SIMPAR S.A.", "sotp_holding"),
        _c("CSAN", "019836", "COSAN S.A.", "sotp_holding"),
        # ── Seguradoras & Resseguros ──────────────────────────────────────────
        _c("BBSE", "023159", "BB SEGURIDADE PARTICIPAÇÕES S.A.", "gordon_ddm", ["bbse", "bb seguridade"], "seguradora_estatal"),
        _c("CXSE", "023795", "CAIXA SEGURIDADE PARTICIPAÇÕES S.A.", "gordon_ddm", ["cxse", "caixa seguridade"], "seguradora_estatal"),
        _c("PSSA", "016659", "PORTO SEGURO S.A.", "gordon_ddm", sector_key="seguradora_privada"),
        _c("IRBR", "024180", "IRB - BRASIL RESSEGUROS S.A.", "gordon_ddm", sector_key="seguradora_privada"),
        # ── Saneamento & Energia (Concessões / Utilities) ─────────────────────
        _c("SAPR", "018627", "CIA SANEAMENTO DO PARANA - SANEPAR", "dcf_fcff", ["sapr", "sanepar"], "concessao_estatal"),
        _c("SBSP", "014443", "CIA SANEAMENTO BASICO EST SAO PAULO", "dcf_fcff", ["sbsp", "sabesp"], "concessao_privada"),
        _c("CSMG", "019445", "CIA SANEAMENTO DE MINAS GERAIS-COPASA MG", "dcf_fcff", ["csmg", "copasa"], "concessao_estatal"),
        _c("CPFE", "018660", "CPFL ENERGIA S.A.", "dcf_fcff", ["cpfe", "cpfl"], "concessao_privada"),
        _c("EGIE", "017329", "ENGIE BRASIL ENERGIA S.A.", "dcf_fcff", ["egie", "engie"], "concessao_privada"),
        _c("EQTL", "020010", "EQUATORIAL S.A.", "dcf_fcff", ["eqtl", "equatorial"], "concessao_privada"),
        _c("ENGI", "015253", "ENERGISA S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("CMIG", "002453", "CIA ENERGETICA DE MINAS GERAIS - CEMIG", "dcf_fcff", ["cmig", "cemig"], "concessao_estatal"),
        _c("CPLE", "014311", "CIA PARANAENSE DE ENERGIA - COPEL", "dcf_fcff", ["cple", "copel"], "concessao_privada"),
        _c("TAEE", "020257", "TRANSMISSORA ALIANÇA DE ENERGIA ELÉTRICA S.A.", "dcf_fcff", ["taee", "taesa"], "concessao_privada"),
        _c("ISAE", "018716", "ISA ENERGIA BRASIL S.A.", "dcf_fcff", ["isae", "trpl", "isa energia", "cteep"], "concessao_privada"),
        _c("TRPL", "018716", "ISA ENERGIA BRASIL S.A.", "dcf_fcff", ["isae", "trpl", "isa energia", "cteep"], "concessao_privada"),
        _c("AURE", "026620", "AUREN ENERGIA S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("ENEV", "021237", "ENEVA S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("NEOE", "015539", "NEOENERGIA S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("ALUP", "021490", "ALUPAR INVESTIMENTO S/A", "dcf_fcff", sector_key="concessao_privada"),
        _c("ELET", "002437", "CENTRAIS ELET BRAS S.A. - ELETROBRAS", "dcf_fcff", sector_key="concessao_privada"),
        _c("AXIA", "002437", "CENTRAIS ELET BRAS S.A. - ELETROBRAS", "dcf_fcff", sector_key="concessao_privada"),
        # ── Telecomunicações ──────────────────────────────────────────────────
        _c("TIMS", "024929", "TIM S.A.", "dcf_fcff", ["tims", "tim ", "tim-", "tim."], "telecom_privada"),
        _c("VIVT", "017671", "TELEFÔNICA BRASIL S.A.", "dcf_fcff", ["vivt", "telefonica", "telefônica", "vivo"], "telecom_privada"),
        _c("FIQE", "026050", "UNIFIQUE TELECOMUNICAÇÕES S.A.", "dcf_fcff", sector_key="telecom_privada"),
        _c("BRST", "025992", "BRISANET SERVICOS DE TELECOMUNICACOES S.A.", "dcf_fcff", sector_key="telecom_privada"),
        _c("DESK", "026026", "DESKTOP S.A.", "dcf_fcff", sector_key="telecom_privada"),
        _c("OIBR", None, "OI S.A.", "dcf_fcff", sector_key="telecom_privada"),
        # ── Saúde (Operadoras ANS vs Hospitais/Diagnósticos/Verticalizadas) ───
        _c("SAUD", None, "BRADSAUDE S.A.", "saude_ans"),
        _c("ODPV", "020125", "ODONTOPREV S.A.", "saude_ans", ["odpv", "odontoprev"]),
        _c("RDOR", "025380", "REDE D'OR SÃO LUIZ S.A.", "dcf_fcff", ["rdor", "rede d'or", "rede dor"]),
        _c("HAPV", "024392", "HAPVIDA PARTICIPACOES E INVESTIMENTOS S.A.", "dcf_fcff", ["hapv", "hapvida"]),
        _c("QUAL", "022497", "QUALICORP CONSULTORIA E CORRETORA DE SEGUROS S.A.", "dcf_fcff"),
        _c("FLRY", "021881", "FLEURY S.A.", "dcf_fcff"),
        _c("MATD", "025720", "HOSPITAL MATER DEI S.A.", "dcf_fcff"),
        # ── Varejo, Pharma, Indústria, Commodities, Logística & Outros ────────
        _c("RADL", "005258", "RAIA DROGASIL S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("HYPE", "021431", "HYPERA S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("VALE", "004170", "VALE S.A.", "dcf_fcff", ["vale"]),
        _c("PETR", "009512", "PETROLEO BRASILEIRO S.A. PETROBRAS", "dcf_fcff", ["petr", "petrobras"]),
        _c("PRIO", "022187", "PRIO S.A.", "dcf_fcff", ["prio"]),
        _c("RECV", "025780", "PETRORECONCAVO S.A.", "dcf_fcff"),
        _c("BRAV", "025291", "BRAVA ENERGIA S.A.", "dcf_fcff"),
        _c("UGPA", "018465", "ULTRAPAR PARTICIPACOES S.A.", "dcf_fcff"),
        _c("VBBR", "024295", "VIBRA ENERGIA S.A.", "dcf_fcff"),
        _c("WEGE", "005410", "WEG S.A.", "dcf_fcff", ["wege", "weg"], "industria_varejo"),
        _c("TUPY", None, "TUPY S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("INTB", None, "INTELBRAS S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("EMBR", "020087", "EMBRAER S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("SUZB", "013986", "SUZANO S.A.", "dcf_fcff", ["suzb", "suzano"]),
        _c("KLBN", "012653", "KLABIN S.A.", "dcf_fcff", ["klbn", "klabin"]),
        _c("SLCE", None, "SLC AGRÍCOLA S.A.", "dcf_fcff"),
        _c("GGBR", "003980", "GERDAU S.A.", "dcf_fcff"),
        _c("GOAU", "008656", "METALURGICA GERDAU S.A.", "dcf_fcff"),
        _c("CSNA", "004030", "CIA SIDERURGICA NACIONAL", "dcf_fcff"),
        _c("USIM", "011592", "USINAS SID DE MINAS GERAIS S.A.-USIMINAS", "dcf_fcff"),
        _c("JBSS", "020575", "JBS S.A.", "dcf_fcff"),
        _c("BRFS", "016292", "BRF S.A.", "dcf_fcff"),
        _c("BEEF", "020931", "MINERVA S.A.", "dcf_fcff"),
        _c("ABEV", "023264", "AMBEV S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("LREN", "008133", "LOJAS RENNER S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("MGLU", "022470", "MAGAZINE LUIZA S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("ASAI", "025593", "SENDAS DISTRIBUIDORA S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("CRFB", "024171", "ATACADÃO S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("RENT", "019739", "LOCALIZA RENT A CAR S.A.", "dcf_fcff", ["rent", "localiza"], "industria_varejo"),
        _c("MOVI", "024058", "MOVIDA PARTICIPAÇÕES S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("VAMO", "025518", "VAMOS LOCAÇÃO DE CAMINHÕES, MÁQUINAS E EQUIPAMENTOS S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("RAIL", "017450", "RUMO S.A.", "dcf_fcff", ["rail", "rumo"], "concessao_privada"),
        _c("CCRO", "018821", "CCR S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("MOTV", "018821", "MOTIVA INFRAESTRUTURA DE MOBILIDADE S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("ECOR", "019453", "ECORODOVIAS INFRAESTRUTURA E LOGÍSTICA S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("STBP", "017639", "SANTOS BRASIL PARTICIPACOES S.A.", "dcf_fcff", sector_key="concessao_privada"),
        _c("B3SA", "021610", "B3 S.A. - BRASIL, BOLSA, BALCÃO", "dcf_fcff", ["b3sa", "b3"]),
        _c("TOTS", "019992", "TOTVS S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("LWSA", "024910", "LWSA S.A.", "dcf_fcff", sector_key="industria_varejo"),
        _c("MULT", "020982", "MULTIPLAN - EMPREEND IMOBILIARIOS S.A.", "dcf_fcff"),
        _c("IGTI", "026395", "IGUATEMI S.A.", "dcf_fcff"),
        _c("ALOS", "022357", "ALLOS S.A.", "dcf_fcff"),
        _c("CYRE", "014460", "CYRELA BRAZIL REALTY S.A.EMPREEND E PART", "dcf_fcff"),
        _c("DIRR", "021857", "DIRECIONAL ENGENHARIA S.A.", "dcf_fcff"),
        _c("CURY", "025232", "CURY CONSTRUTORA E INCORPORADORA S.A.", "dcf_fcff"),
        _c("MRVE", "020915", "MRV ENGENHARIA E PARTICIPACOES S.A.", "dcf_fcff"),
        _c("EZTC", "020770", "EZTEC EMPREEND. E PARTICIPACOES S.A.", "dcf_fcff"),
    ]
)


def normalize_ticker_prefix(ticker: str) -> str:
    """Normaliza o ticker removendo espaços, convertendo para maiúsculas e removendo dígitos finais."""
    return re.sub(r"\d+$", "", ticker.strip().upper())


def lookup_company(ticker: str) -> CompanyProfile | None:
    """Busca o perfil da companhia no registro unificado a partir do ticker ou prefixo."""
    prefix = normalize_ticker_prefix(ticker)
    if not prefix:
        return None
    return COMPANY_REGISTRY.get(prefix)


def get_pdf_aliases(ticker: str, denom_cia: str = "") -> list[str]:
    """Retorna aliases ordenados e sem duplicatas para localizar PDFs locais da empresa."""
    clean_ticker = ticker.strip().upper()
    prefix = normalize_ticker_prefix(clean_ticker)
    profile = lookup_company(clean_ticker)

    base_aliases = (
        list(profile.pdf_aliases)
        if (profile is not None and profile.pdf_aliases)
        else [prefix.lower(), clean_ticker.lower()]
    )

    aliases: list[str] = []

    def _add(alias: str) -> None:
        if alias and alias not in aliases:
            aliases.append(alias)

    for al in base_aliases:
        _add(al)

    if clean_ticker:
        _add(clean_ticker.lower())

    for tok in re.split(r"[\s\-/]+", (denom_cia or "").lower()):
        tok_clean = re.sub(r"[^a-záàâãéêíóôõúç0-9]", "", tok)
        if len(tok_clean) >= 4 and tok_clean not in PDF_ALIAS_STOP_WORDS:
            _add(tok_clean)

    return aliases


def get_sector_risk_profile(sector_key: str) -> SectorRiskProfile:
    """Retorna o perfil de risco setorial vinculante para a chave informada."""
    key = sector_key.strip().lower()
    if key not in SECTOR_RISK_PROFILES:
        raise ValueError(f"Perfil de risco setorial desconhecido: '{sector_key}'.")
    return SECTOR_RISK_PROFILES[key]
