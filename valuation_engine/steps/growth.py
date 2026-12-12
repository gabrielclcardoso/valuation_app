"""Passos puros de cálculo de CAGR e validação do Triângulo de Crescimento."""

from valuation_engine.schemas.common import MarketShareDynamics
from valuation_engine.schemas.outputs import G1Decomposition, GrowthValidationResult


def calculate_cagr(valor_inicial: float, valor_final: float, periodos: int) -> float:
    """Calcula a taxa de crescimento anual composta (CAGR) em porcentagem.

    Retorna 0.0 se valores forem inválidos ou períodos <= 0.
    """
    if valor_inicial <= 0 or valor_final <= 0 or periodos <= 0:
        return 0.0
    return round(((valor_final / valor_inicial) ** (1.0 / periodos) - 1.0) * 100.0, 2)


def validate_growth_triangle(
    fclf_inicial: float,
    taxas_crescimento: list[float],
    cresc_perp: float,
    historico_fcf: list[float] | None = None,
    cagr_historico: float | None = None,
    market_share_dinamica: MarketShareDynamics | None = None,
    decomposicao_g1: tuple[float, float, float] | list[float] | None = None,
    analise_competitiva: str = "",
    validar_soma_g1: bool = True,
) -> GrowthValidationResult:
    """Analisa a consistência do crescimento projetado frente ao histórico e dinâmica concorrencial."""
    cagr_apurado: float | None = None
    media_historica: float | None = None
    desvio_base_pct: float | None = None

    if historico_fcf and len(historico_fcf) >= 2:
        periodos = len(historico_fcf) - 1
        cagr_apurado = calculate_cagr(historico_fcf[0], historico_fcf[-1], periodos)
        media_historica = sum(historico_fcf) / len(historico_fcf)
        if media_historica > 0:
            desvio_base_pct = round(((fclf_inicial - media_historica) / media_historica) * 100.0, 2)
    elif cagr_historico is not None:
        cagr_apurado = round(float(cagr_historico), 2)

    if taxas_crescimento:
        is_descending_or_stable = all(
            taxas_crescimento[i] >= taxas_crescimento[i + 1] for i in range(len(taxas_crescimento) - 1)
        )
        converge_proximo_perp = abs(taxas_crescimento[-1] - cresc_perp) <= 1.5
        convergencia_perpetuidade = is_descending_or_stable and converge_proximo_perp
    else:
        convergencia_perpetuidade = False

    status_coerencia: str = "nao_informado"
    mensagem_coerencia: str | None = None
    if cagr_apurado is not None and taxas_crescimento:
        g1 = taxas_crescimento[0]
        if g1 > cagr_apurado + 3.0:
            status_coerencia = "alerta_aceleracao"
            mensagem_coerencia = (
                f"Taxa g1 ({g1:.1f}%) projeta aceleração frente ao CAGR histórico ({cagr_apurado:.1f}%). "
                "Exige gatilho de investimento (CapEx) ou ganho comprovado de market share."
            )
        else:
            status_coerencia = "coerente"
            mensagem_coerencia = (
                f"Taxa g1 ({g1:.1f}%) compatível com a capacidade histórica demonstrada ({cagr_apurado:.1f}% a.a.)."
            )

    alerta_base: str | None = None
    if desvio_base_pct is not None and abs(desvio_base_pct) > 25.0:
        alerta_base = (
            f"O FCFF inicial (R$ {fclf_inicial:,.2f} Mi) desvia {desvio_base_pct:+.1f}% da média histórica "
            f"(R$ {media_historica:,.2f} Mi). Verifique se o ano-base inclui efeitos não recorrentes ou NCG atípico."
        )

    decomposicao: G1Decomposition | None = None
    if decomposicao_g1 and len(decomposicao_g1) == 3:
        ipca, volume, share_pricing = [round(float(v), 2) for v in decomposicao_g1]
        soma = round(ipca + volume + share_pricing, 2)
        g1_adotado = (
            round(float(taxas_crescimento[0]), 2)
            if (taxas_crescimento and validar_soma_g1)
            else soma
        )
        diferenca = round(soma - g1_adotado, 2)
        if validar_soma_g1 and abs(diferenca) > 0.05:
            raise ValueError(
                f"Inconsistência na decomposição de g1: a soma dos vetores ({soma:.2f}%) "
                f"difere da taxa g1 informada ({g1_adotado:.2f}%) em {diferenca:+.2f} p.p. "
                "(tolerância máxima: 0.05 p.p.)."
            )
        decomposicao = G1Decomposition(
            ipca=ipca,
            volume_setor=volume,
            market_share_pricing=share_pricing,
            soma=soma,
            g1_adotado=g1_adotado,
            diferenca=diferenca,
        )

    return GrowthValidationResult(
        cagr_historico_pct=cagr_apurado,
        historico_fcf=[round(float(v), 2) for v in historico_fcf] if historico_fcf else None,
        media_historica_fcf=round(media_historica, 2) if media_historica is not None else None,
        desvio_ano_base_pct=desvio_base_pct,
        market_share_dinamica=market_share_dinamica,
        analise_competitiva=analise_competitiva,
        decomposicao_g1=decomposicao,
        convergencia_perpetuidade=convergencia_perpetuidade,
        status_coerencia=status_coerencia,  # type: ignore[arg-type]
        mensagem_coerencia=mensagem_coerencia,
        alerta_base=alerta_base,
    )
