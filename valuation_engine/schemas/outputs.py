"""Schemas Pydantic v2 para resultados canônicos de valuation e validação pré-cálculo (Modo Cego)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from valuation_engine.schemas.common import (
    AuditMetadata,
    BazinResult,
    GuardrailReport,
    MarketShareDynamics,
    ModelType,
    ProjectionYear,
    ScenarioResult,
    TerminalValueResult,
)
from valuation_engine.schemas.inputs import ValuationRequest


class G1Decomposition(BaseModel):
    model_config = ConfigDict()

    ipca: float
    volume_setor: float
    market_share_pricing: float
    soma: float
    g1_adotado: float
    diferenca: float


class GrowthValidationResult(BaseModel):
    model_config = ConfigDict()

    cagr_historico_pct: float | None = None
    historico_fcf: list[float] | None = None
    media_historica_fcf: float | None = None
    desvio_ano_base_pct: float | None = None
    market_share_dinamica: MarketShareDynamics | None = None
    analise_competitiva: str = ""
    decomposicao_g1: G1Decomposition | None = None
    convergencia_perpetuidade: bool = False
    status_coerencia: Literal["nao_informado", "coerente", "alerta_aceleracao"] = "nao_informado"
    mensagem_coerencia: str | None = None
    alerta_base: str | None = None


class QuasiDebtResult(BaseModel):
    model_config = ConfigDict()

    divida_financeira_liquida: float
    passivos_contingentes_bruto: float
    passivos_contingentes_liquidos: float
    beneficio_fiscal_quase_divida_mi: float
    passivos_regulatorios: float
    ativo_regulatorio_mi: float
    outros_passivos_nao_dedutiveis: float
    outros_passivos_deduzidos: float
    divida_total_ajustada: float
    usa_cenario_ajustado: bool


class ResolvedStakeResult(BaseModel):
    model_config = ConfigDict()

    nome: str
    ticker: str
    quantidade_acoes_mi: float
    preco_mercado: float
    preco_justo_intrinseco: float
    fonte_preco_intrinseco: Literal["intrinseco_calculado", "valuation_ref"]
    valor_mercado_bruto_mi: float
    valor_intrinseco_bruto_mi: float
    dpa_recebido_pela_holding: float
    proventos_totais_mi: float


class DCFDetails(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["dcf_fcff"] = "dcf_fcff"
    modelo_utilizado: str = "DCF por FCFF (Enterprise Value)"
    fclf_inicial_efetivo: float
    soma_pv_fluxos: float
    terminal: TerminalValueResult
    deficit_capex: float
    provisao_queima_caixa: float
    enterprise_value_bruto: float
    enterprise_value: float
    equity_value: float
    divida: QuasiDebtResult


class FinancialsDetails(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["gordon_ddm"] = "gordon_ddm"
    modelo_utilizado: str
    vpa: float
    roe_adotado_pct: float
    ke_adotado_pct: float
    p_vp_justo_gordon: float
    p_l_justo_implicito: float | None = None
    dividend_yield_justo_pct: float | None = None
    spread_ke_g_pct: float
    limite_spread_ke_g_pct: float
    payout_sustentavel_pct: float
    payout_sustentavel_teorico_pct: float
    crescimento_sustentavel_payout_adotado_pct: float
    lpa_projetado: float
    dpa_ano_base: float
    total_proventos_ano_mi: float


class HoldingDetails(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["sotp_holding"] = "sotp_holding"
    modelo_utilizado: str = "SOTP (Soma das Partes) a Valor Intrínseco com Desconto de Holding"
    total_mercado_bruto_mi: float
    total_intrinseco_bruto_mi: float
    divida_liquida_holding_mi: float
    despesas_adm_holding_anual_mi: float
    vp_despesas_adm_holding_mi: float
    vazamento_pis_cofins_jcp_mi: float
    taxa_desconto_holding_ke_pct: float
    nav_mercado_liquido_mi: float
    nav_intrinseco_liquido_mi: float
    desconto_holding_adotado_pct: float
    desconto_holding_residual_intrinseco_pct: float
    desconto_holding_residual_mercado_pct: float
    dpa_holding_projetado: float
    participacoes: list[ResolvedStakeResult]


class SaudeDetails(BaseModel):
    model_config = ConfigDict()

    modelo: Literal["saude_ans"] = "saude_ans"
    modelo_utilizado: str = "Operadora de Saúde: DDM Regulatório com Restrição de Solvência ANS (RN 569/2022)"
    receita_liquida_mi: float
    sinistralidade_mlr_pct: float
    despesas_adm_comerciais_pct: float
    fator_capital_ans_k_pct: float
    ganhos_float_mi: float
    despesas_juros_fixa_mi: float
    resultado_financeiro_liquido_mi: float
    rf_nominal_pct: float
    lucro_liquido_projetado_mi: float
    retencao_reserva_solvencia_ans_mi: float
    lucro_distribuivel_mi: float
    reserva_livre_acumulada_mi: float
    fcfe_regulatorio_terminal_mi: float
    payout_sustentavel_pct: float
    divida_liquida_deduzida_mi: float = 0.0
    dpa_ano_base: float


ValuationDetails = Annotated[
    DCFDetails | FinancialsDetails | HoldingDetails | SaudeDetails,
    Field(discriminator="modelo"),
]


class ValuationResult(BaseModel):
    model_config = ConfigDict()

    ticker: str
    modelo: ModelType
    preco_justo: float
    preco_teto: float
    margem_seguranca: float
    taxa_desconto_efetiva: float
    cresc_perp_efetivo: float
    num_acoes: float
    audit: AuditMetadata | None = None
    guardrails: GuardrailReport = Field(default_factory=GuardrailReport)
    projecoes: list[ProjectionYear] = Field(default_factory=list)
    cenarios: list[ScenarioResult] = Field(default_factory=list)
    bazin: BazinResult | None = None
    growth_validation: GrowthValidationResult | None = None
    detalhes: ValuationDetails
    inputs: ValuationRequest


class ValidationOnlyResult(BaseModel):
    model_config = ConfigDict()

    ticker: str
    modelo: ModelType
    audit: AuditMetadata
    guardrails: GuardrailReport
    growth_validation: GrowthValidationResult | None = None
    resumo_normalizacao: dict[str, float | int | str | bool | None] = Field(default_factory=dict)
