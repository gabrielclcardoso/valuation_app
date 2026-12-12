"""Schemas comuns, tipos literais, metadados de auditoria, guardrails, WACC e Bazin."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ModelType = Literal["dcf_fcff", "gordon_ddm", "sotp_holding", "saude_ans"]
MarketShareDynamics = Literal["estavel", "ganho", "perda", "monopolio_regulado"]
PenaltyMode = Literal["gradual", "estrito"]


class AuditMetadata(BaseModel):
    model_config = ConfigDict()

    ano_base: int
    trimestre_itr: int = Field(ge=1, le=4)
    fonte_evidencia: str = ""
    empresa: str = ""
    setor: str = ""
    justificativa: str = ""


class GuardrailAdjustment(BaseModel):
    model_config = ConfigDict()

    campo: str
    valor_informado: float | str | bool | None = None
    valor_aplicado: float | str | bool | None = None
    motivo: str


class GuardrailReport(BaseModel):
    model_config = ConfigDict()

    ajustes: list[GuardrailAdjustment] = Field(default_factory=list)
    alertas: list[str] = Field(default_factory=list)


class ProjectionYear(BaseModel):
    model_config = ConfigDict()

    ano: int
    crescimento_pct: float
    fluxo_projetado: float
    valor_presente: float
    extras: dict[str, float] = Field(default_factory=dict)


class TerminalValueResult(BaseModel):
    model_config = ConfigDict()

    fluxo_terminal: float
    valor_terminal_bruto: float
    vp_terminal: float
    fator_anuidade_finita: float | None = None
    vp_rab_indenizavel_em_t_mi: float = 0.0


class ScenarioResult(BaseModel):
    model_config = ConfigDict()

    nome: str
    descricao: str
    equity_value: float | None = None
    nav_liquido_mi: float | None = None
    preco_sem_desconto: float | None = None
    preco_justo: float
    preco_teto: float
    extras: dict[str, float] = Field(default_factory=dict)


class WACCInput(BaseModel):
    model_config = ConfigDict()

    ntnb_real: float
    ipca: float = 3.5
    beta: float
    erp: float = 5.5
    spread_estatal: float = 0.0
    kd_bruto: float | None = None
    aliquota_ir: float = 34.0
    equity_ratio: float = Field(default=1.0, ge=0.0, le=1.0)


class WACCResult(BaseModel):
    model_config = ConfigDict()

    rf_nominal: float
    ke: float
    kd_liquido: float | None = None
    equity_ratio: float
    debt_ratio: float
    wacc: float


class BazinInput(BaseModel):
    model_config = ConfigDict()

    dpa: float
    preco_teto_modelo: float
    taxa_padrao: float = 0.06
    taxa_exigente: float = 0.08
    pct_jcp: float = 0.0
    aliquota_irrf_jcp: float = 15.0


class BazinResult(BaseModel):
    model_config = ConfigDict()

    dpa_projetado: float
    dpa_bruto: float
    dpa_liquido: float
    pct_jcp: float
    aliquota_irrf_jcp: float
    taxa_padrao_pct: float
    taxa_exigente_pct: float
    preco_teto_bazin_6pct: float
    preco_teto_bazin_8pct: float
    yield_on_cost_no_preco_teto_modelo: float
