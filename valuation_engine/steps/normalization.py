"""Passos puros de normalização de fluxo de caixa livre da firma (FCFF) e déficit de CapEx."""

from pydantic import BaseModel, ConfigDict, Field

from valuation_engine.schemas.inputs import DCFInput


class NormalizedDCFFlows(BaseModel):
    model_config = ConfigDict()

    fclf_inicial_efetivo: float
    fluxos_efetivos: list[float] | None = None
    taxas_efetivas: list[float] = Field(default_factory=list)
    is_j_curve: bool = False
    deficit_capex: float = 0.0
    provisao_queima_caixa: float = 0.0
    capex_projetado_usado: float | None = None
    normalizar_capex_fluxo: bool = True


def derive_fcff(
    fco: float,
    capex_projetado: float,
    juros_pagos: float | None = None,
    juros_pagos_no_fco: bool = True,
    aliquota_ir_csll: float = 34.0,
) -> float:
    """Deriva FCFF contábil/normalizado conforme CPC 03: FCO + Juros*(1 - T) - CapEx."""
    tax_rate = float(aliquota_ir_csll) / 100.0
    parcela_juros = (
        abs(float(juros_pagos)) * (1.0 - tax_rate)
        if (juros_pagos_no_fco and juros_pagos is not None)
        else 0.0
    )
    return float(fco) + parcela_juros - abs(float(capex_projetado))


def compute_capex_deficit(
    capex_minimo_historico: float | None,
    capex_projetado: float | None,
    normalizar_capex_fluxo: bool = True,
) -> tuple[float, float]:
    """Calcula déficit de CapEx frente ao mínimo histórico e eventual provisão de queima de caixa."""
    if capex_minimo_historico is None:
        return 0.0, 0.0
    if capex_projetado is None:
        raise ValueError("Para usar capex_minimo_historico, é necessário informar capex_projetado.")

    deficit_capex = max(0.0, float(capex_minimo_historico) - abs(float(capex_projetado)))
    provisao_queima_caixa = 0.0 if normalizar_capex_fluxo else deficit_capex * 5.0
    return deficit_capex, provisao_queima_caixa


def resolve_dcf_cash_flows(req: DCFInput) -> NormalizedDCFFlows:
    """Normaliza fluxos explícitos (Curva J), componentes CPC 03 ou FCLF inicial e truncagem de concessão."""
    if req.concessao is not None and int(req.concessao.prazo_concessao_anos) <= 0:
        raise ValueError("O prazo da concessão (prazo_concessao_anos) deve ser maior que zero.")

    capex_proj = (
        req.telecom.capex_projetado
        if (req.telecom and req.telecom.capex_projetado is not None)
        else (req.fcff_componentes.capex_projetado if req.fcff_componentes else None)
    )
    capex_min = req.telecom.capex_minimo_historico if req.telecom else None
    normalizar_capex = req.telecom.normalizar_capex_fluxo if req.telecom else True

    deficit_capex, provisao_queima_caixa = compute_capex_deficit(
        capex_minimo_historico=capex_min,
        capex_projetado=capex_proj,
        normalizar_capex_fluxo=normalizar_capex,
    )

    prazo_concessao = int(req.concessao.prazo_concessao_anos) if req.concessao is not None else None

    if req.fluxos_explicitos is not None and len(req.fluxos_explicitos) > 0:
        fluxos_efetivos = [
            float(f) - (deficit_capex if normalizar_capex else 0.0)
            for f in req.fluxos_explicitos
        ]
        if prazo_concessao is not None and prazo_concessao < len(fluxos_efetivos):
            fluxos_efetivos = fluxos_efetivos[:prazo_concessao]

        if float(fluxos_efetivos[-1]) <= 0:
            raise ValueError(
                f"O último fluxo explícito da Curva J (FCFF_T = R$ {fluxos_efetivos[-1]} Mi) "
                "deve ser estritamente positivo para ancorar o Valor Terminal."
            )

        fclf_inicial = (
            float(req.fclf_inicial)
            if req.fclf_inicial is not None
            else float(fluxos_efetivos[0])
        )
        return NormalizedDCFFlows(
            fclf_inicial_efetivo=fclf_inicial,
            fluxos_efetivos=fluxos_efetivos,
            taxas_efetivas=[],
            is_j_curve=True,
            deficit_capex=deficit_capex,
            provisao_queima_caixa=provisao_queima_caixa,
            capex_projetado_usado=capex_proj,
            normalizar_capex_fluxo=normalizar_capex,
        )

    if req.fclf_inicial is not None:
        fclf_base = float(req.fclf_inicial)
    elif req.fcff_componentes is not None:
        comp = req.fcff_componentes
        if comp.juros_pagos is None and comp.juros_pagos_no_fco:
            raise ValueError(
                "É necessário informar fclf_inicial OU (fco, juros_pagos e capex_projetado)."
            )
        fclf_base = derive_fcff(
            fco=comp.fco,
            capex_projetado=comp.capex_projetado,
            juros_pagos=comp.juros_pagos,
            juros_pagos_no_fco=comp.juros_pagos_no_fco,
            aliquota_ir_csll=comp.aliquota_ir_csll,
        )
    else:
        raise ValueError(
            "É necessário informar fclf_inicial OU (fco, juros_pagos e capex_projetado)."
        )

    if normalizar_capex and deficit_capex > 0.0:
        fclf_base = fclf_base - deficit_capex

    if fclf_base <= 0:
        raise ValueError(
            f"O FCFF do ano-base deve ser estritamente positivo (R$ {fclf_base} Mi) para projeção "
            "por taxa de crescimento 'g'. Para projetos em Curva J com anos iniciais negativos, "
            "utilize fluxos_explicitos."
        )

    if not req.taxas_crescimento:
        raise ValueError("É necessário informar taxas_crescimento ou fluxos_explicitos.")

    taxas_efetivas = [float(t) for t in req.taxas_crescimento]
    if prazo_concessao is not None and prazo_concessao < len(taxas_efetivas):
        taxas_efetivas = taxas_efetivas[:prazo_concessao]

    return NormalizedDCFFlows(
        fclf_inicial_efetivo=fclf_base,
        fluxos_efetivos=None,
        taxas_efetivas=taxas_efetivas,
        is_j_curve=False,
        deficit_capex=deficit_capex,
        provisao_queima_caixa=provisao_queima_caixa,
        capex_projetado_usado=capex_proj,
        normalizar_capex_fluxo=normalizar_capex,
    )
