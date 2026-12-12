"""Schemas Pydantic v2 para ingestão contábil da CVM e fatiamento cirúrgico de PDFs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CapitalStructure(BaseModel):
    model_config = ConfigDict()

    dt_refer: str
    versao: int
    escala_acoes_detectada: Literal["MILHAR", "UNIDADE"]
    acoes_on_total_mi: float
    acoes_pn_total_mi: float
    acoes_total_emitidas_mi: float
    acoes_tesouraria_mi: float
    acoes_on_ex_tesouraria_mi: float
    acoes_pn_ex_tesouraria_mi: float
    acoes_ex_tesouraria_mi: float


class AccountLine(BaseModel):
    model_config = ConfigDict()

    conta: str
    descricao: str
    valor_mi: float


class BalanceSheetSnapshot(BaseModel):
    model_config = ConfigDict()

    dt_refer: str
    dt_fim_exerc: str
    escopo: str
    is_bank_schema: bool
    caixa_e_equivalentes_mi: float
    aplicacoes_financeiras_cp_mi: float
    caixa_total_liquidez_mi: float
    divida_cp_ex_ifrs16_mi: float
    divida_lp_ex_ifrs16_mi: float
    divida_bruta_ex_ifrs16_mi: float
    passivo_arrendamento_ifrs16_cp_mi: float
    passivo_arrendamento_ifrs16_lp_mi: float
    passivo_arrendamento_ifrs16_total_mi: float
    divida_bruta_com_ifrs16_mi: float
    divida_liquida_ex_ifrs16_mi: float
    divida_liquida_com_ifrs16_mi: float
    provisoes_contingencias_cpc25_mi: float
    provisoes_fiscais_mi: float
    provisoes_trabalhistas_civeis_mi: float
    pct_contingencia_dedutivel_cvm: float | None = None
    passivo_atuarial_previdencia_mi: float
    passivo_regulatorio_bruto_mi: float
    ativo_regulatorio_bruto_mi: float
    passivo_regulatorio_liquido_mi: float
    patrimonio_liquido_consolidado_mi: float
    participacao_nao_controladores_mi: float
    patrimonio_liquido_controlador_mi: float
    vpa_controlador_rs: float
    detalhes_passivo: list[AccountLine] = Field(default_factory=list)


class PeriodFinancials(BaseModel):
    model_config = ConfigDict()

    periodo: str
    escopo: str
    receita_liquida_mi: float
    resultado_bruto_mi: float
    ebit_mi: float
    depreciacao_amortizacao_mi: float
    ebitda_contabil_aprox_mi: float
    equivalencia_patrimonial_mi: float
    resultado_financeiro_mi: float
    despesas_financeiras_dre_mi: float
    ebt_mi: float
    ir_csll_mi: float
    lucro_liquido_consolidado_mi: float
    lucro_liquido_controlador_mi: float
    roe_contabil_pct: float | None = None
    fco_reportado_mi: float
    fci_reportado_mi: float
    fcf_financiamento_mi: float
    juros_pagos_no_fco: bool
    juros_pagos_fco_mi: float
    juros_pagos_financiamento_mi: float
    juros_arrendamento_pagos_mi: float
    principal_arrendamento_pago_mi: float
    desembolso_total_arrendamento_mi: float
    capex_imobilizado_intangivel_mi: float
    dividendos_jcp_pagos_mi: float
    dividendos_jcp_recebidos_mi: float
    fcff_contabil_com_ifrs16_mi: float
    fcff_contabil_ex_ifrs16_mi: float
    detalhes_dfc: list[AccountLine] = Field(default_factory=list)


class IndividualHoldingSnapshot(BaseModel):
    model_config = ConfigDict()

    dt_refer: str | None = None
    caixa_total_liquidez_mi: float
    divida_bruta_ex_ifrs16_mi: float
    divida_liquida_ex_ifrs16_mi: float
    despesas_gerais_adm_anual_dfp_mi: float
    dividendos_jcp_recebidos_anual_dfp_mi: float


class DCFHistoricalSummary(BaseModel):
    model_config = ConfigDict()

    anos: list[int]
    historico_fcff_com_ifrs16_mi: list[float]
    cagr_fcff_com_ifrs16_pct: float | None = None
    historico_fcff_ex_ifrs16_mi: list[float]
    cagr_fcff_ex_ifrs16_pct: float | None = None


class CvmAccountingDossier(BaseModel):
    model_config = ConfigDict()

    ticker: str
    cd_cvm: str
    cnpj_cia: str | None = None
    denom_cia: str | None = None
    ano_base_dfp: int
    ano_itr: int
    trimestre_itr: int | None = None
    capital_social: CapitalStructure | None = None
    balanco_itr_recente: BalanceSheetSnapshot | None = None
    balanco_dfp_anual: BalanceSheetSnapshot | None = None
    controladora_individual: IndividualHoldingSnapshot | None = None
    historico_anual: dict[str, PeriodFinancials] = Field(default_factory=dict)
    itr_acumulado_ytd: PeriodFinancials | None = None
    resumo_series_dcf: DCFHistoricalSummary


class PdfPageSlice(BaseModel):
    model_config = ConfigDict()

    pagina: int
    score: int
    topicos: list[str]
    trecho: str


class PdfDocumentSlices(BaseModel):
    model_config = ConfigDict()

    filename: str
    doc_kind: str
    size_kb: float
    total_pages: int
    sliced_pages_count: int
    slices: list[PdfPageSlice]


class PdfDossier(BaseModel):
    model_config = ConfigDict()

    ticker: str
    reports_dir: str
    matched_pdfs_count: int
    documents: list[PdfDocumentSlices]


class PreparedDossier(BaseModel):
    model_config = ConfigDict()

    ticker: str
    cvm: CvmAccountingDossier
    pdfs_locais: PdfDossier | None = None
