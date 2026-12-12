"""Schemas Pydantic v2 para requisições/inputs canônicos dos 4 modelos de valuation."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from valuation_engine.schemas.common import (
    AuditMetadata,
    MarketShareDynamics,
    PenaltyMode,
)


def _normalize_ticker(value: str) -> str:
    return value.strip().upper()


class FCFFComponents(BaseModel):
    model_config = ConfigDict()

    fco: float
    juros_pagos: float | None = None
    capex_projetado: float
    juros_pagos_no_fco: bool = True
    aliquota_ir_csll: float = 34.0


class ConcessionConfig(BaseModel):
    model_config = ConfigDict()

    prazo_concessao_anos: int
    rab_indenizavel_mi: float = 0.0


class QuasiDebtInput(BaseModel):
    model_config = ConfigDict()

    divida_financeira_liquida: float = 0.0
    passivos_contingentes: float = 0.0
    pct_contingencia_dedutivel: float | None = None
    passivos_regulatorios: float = 0.0
    outros_passivos: float = 0.0
    aliquota_ir_csll: float = 34.0


class GrowthContextInput(BaseModel):
    model_config = ConfigDict()

    historico_fcf: list[float] | None = None
    cagr_historico: float | None = None
    market_share_dinamica: MarketShareDynamics | None = None
    decomposicao_g1: tuple[float, float, float] | None = None
    analise_competitiva: str = ""


class TelecomGuardrailInput(BaseModel):
    model_config = ConfigDict()

    ifrs16_expurgado: bool = False
    capex_minimo_historico: float | None = None
    capex_projetado: float | None = None
    normalizar_capex_fluxo: bool = True
    teto_crescimento_oligopolio: float | None = None


class DCFInput(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["dcf_fcff"] = "dcf_fcff"
    ticker: str
    ntnb: float = 6.0
    fclf_inicial: float | None = None
    fcff_componentes: FCFFComponents | None = None
    taxas_crescimento: list[float] = Field(default_factory=list)
    fluxos_explicitos: list[float] | None = None
    wacc: float
    alavancagem_otima_pct: float | None = None
    cresc_perp: float
    divida: QuasiDebtInput = Field(default_factory=QuasiDebtInput)
    concessao: ConcessionConfig | None = None
    num_acoes: float
    margem_seguranca: float = 20.0
    dpa_projetado: float = 0.0
    pct_jcp: float = 0.0
    aliquota_irrf_jcp: float = Field(default=15.0, ge=0.0, le=100.0)
    growth_context: GrowthContextInput | None = None
    telecom: TelecomGuardrailInput | None = None
    audit: AuditMetadata | None = None

    @field_validator("ticker")
    @classmethod
    def _clean_ticker(cls, v: str) -> str:
        return _normalize_ticker(v)


class FinancialsInput(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["gordon_ddm"] = "gordon_ddm"
    ticker: str
    tipo: Literal["banco", "seguradora"] = "banco"
    ntnb: float | None = None
    ipca: float = 3.5
    vpa: float
    roe: float
    ke: float
    cresc_perp: float
    payout: float | None = 50.0
    dpa_projetado: float | None = None
    taxas_crescimento_dpa: list[float] | None = None
    alinhar_dpa_base_ano1: bool = True
    num_acoes: float
    margem_seguranca: float = 20.0
    pct_jcp: float = 0.0
    aliquota_irrf_jcp: float = Field(default=15.0, ge=0.0, le=100.0)
    modo_penalizacao: PenaltyMode = "gradual"
    roe_10a: float | None = None
    pdd_atual: float | None = None
    pdd_media_5a: float | None = None
    sinistralidade_atual: float | None = None
    sinistralidade_media_5a: float | None = None
    prazo_acordo_anos: float | None = None
    audit: AuditMetadata | None = None

    @field_validator("ticker")
    @classmethod
    def _clean_ticker(cls, v: str) -> str:
        return _normalize_ticker(v)


class BlindValuationRef(BaseModel):
    model_config = ConfigDict()

    valuation_json_path: str


class HoldingStakeInput(BaseModel):
    model_config = ConfigDict()

    nome: str
    ticker: str = ""
    quantidade_acoes: float
    preco_mercado: float
    preco_justo_intrinseco: float | None = None
    valuation_ref: BlindValuationRef | None = None
    dpa_esperado: float = 0.0

    @field_validator("ticker")
    @classmethod
    def _clean_ticker(cls, v: str) -> str:
        return _normalize_ticker(v)


class HoldingInput(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["sotp_holding"] = "sotp_holding"
    ticker: str
    ntnb: float = 6.0
    ipca: float = 3.5
    participacoes: list[HoldingStakeInput]
    divida_liquida_holding: float
    num_acoes_holding: float
    desconto_holding_pct: float = 20.0
    despesas_adm_holding: float = 0.0
    ke_holding: float = 12.0
    aliquota_ir_holding_pct: float = 0.0
    deduzir_despesas_do_desconto: bool = True
    margem_seguranca: float = 20.0
    dpa_projetado_holding: float | None = None
    pct_jcp: float = 0.0
    aliquota_irrf_jcp: float = Field(default=15.0, ge=0.0, le=100.0)
    audit: AuditMetadata | None = None

    @field_validator("ticker")
    @classmethod
    def _clean_ticker(cls, v: str) -> str:
        return _normalize_ticker(v)


class SaudeInput(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["saude_ans"] = "saude_ans"
    ticker: str
    ntnb: float = 6.0
    ipca: float = 3.5
    receita_liquida: float
    sinistralidade_mlr_pct: float
    despesas_adm_comerciais_pct: float = 12.0
    ganhos_float: float
    despesas_juros_fixa: float
    aliquota_ir_csll_pct: float = 34.0
    exigencia_capital_ans_pct: float = 10.0
    payout_sustentavel_pct: float = 60.0
    ke: float
    cresc_perp: float
    taxas_crescimento_receita: list[float] | None = None
    reinvestir_retencao_voluntaria_no_float: bool = True
    num_acoes: float
    divida_liquida: float = 0.0
    margem_seguranca: float = 20.0
    pct_jcp: float = 0.0
    aliquota_irrf_jcp: float = Field(default=15.0, ge=0.0, le=100.0)
    audit: AuditMetadata | None = None

    @field_validator("ticker")
    @classmethod
    def _clean_ticker(cls, v: str) -> str:
        return _normalize_ticker(v)


ValuationRequest = Annotated[
    DCFInput | FinancialsInput | HoldingInput | SaudeInput,
    Field(discriminator="modelo"),
]
