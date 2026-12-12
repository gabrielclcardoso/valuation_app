"""Roteador inteligente de elegibilidade e seleção de metodologia de valuation para a B3."""

from pydantic import BaseModel, ConfigDict

from valuation_engine.registry.companies import lookup_company
from valuation_engine.schemas.common import ModelType


class RouteDecision(BaseModel):
    model_config = ConfigDict()

    ticker: str
    modelo_recomendado: ModelType
    metodologia: str
    justificativa: str


_DESCRICOES_MODELO: dict[ModelType, tuple[str, str]] = {
    "dcf_fcff": (
        "DCF por FCFF (Fluxo Livre da Firma descontado por WACC)",
        "Empresa intensiva em capital, concessão ou indústria com geração operacional e dívida financeira estruturada.",
    ),
    "gordon_ddm": (
        "Gordon Growth (ROE vs Ke) & DDM de Dividendos",
        "Instituição financeira ou seguradora onde dívida/depósitos são operacionais e a geração livre ao acionista é o dividendo regulatório.",
    ),
    "sotp_holding": (
        "SOTP (Soma das Partes a Valor Intrínseco) & Desconto de Holding",
        "Holding pura ou mista com receitas de equivalência patrimonial e participações em empresas investidas.",
    ),
    "saude_ans": (
        "DDM / FCFE Regulatório com Restrição de Solvência da ANS",
        "Operadora de planos de saúde sujeita a provisões técnicas e exigências de capital mínimo da ANS.",
    ),
}


def route_company(ticker: str, setor: str = "") -> RouteDecision:
    """Retorna a decisão estruturada de roteamento metodológico para o ticker ou setor informado."""
    tick = ticker.strip().upper()
    setor_lower = setor.strip().lower()

    profile = lookup_company(tick)
    if profile is not None:
        modelo: ModelType = profile.default_model
    elif any(s in setor_lower for s in ["banco", "bancário", "bancario", "financeiro"]):
        modelo = "gordon_ddm"
    elif any(
        s in setor_lower
        for s in ["seguradora", "seguros", "ressegur", "previdência", "previdencia", "corretora"]
    ):
        modelo = "gordon_ddm"
    elif "holding" in setor_lower and not any(
        s in setor_lower
        for s in ["elétrica", "eletrica", "energia", "saneamento", "infraestrutura"]
    ):
        modelo = "sotp_holding"
    elif any(
        s in setor_lower
        for s in [
            "operadora de saúde",
            "operadora de saude",
            "plano de saúde",
            "plano de saude",
            "saúde suplementar",
            "saude suplementar",
        ]
    ):
        modelo = "saude_ans"
    else:
        modelo = "dcf_fcff"

    metodologia, justificativa = _DESCRICOES_MODELO[modelo]
    return RouteDecision(
        ticker=tick,
        modelo_recomendado=modelo,
        metodologia=metodologia,
        justificativa=justificativa,
    )
