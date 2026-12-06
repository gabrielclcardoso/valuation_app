"""Testes unitários para cálculo de CAGR e validação do Triângulo de Crescimento."""

import pytest

from valuation_engine.steps.growth import calculate_cagr, validate_growth_triangle


class TestGrowth:
    def test_calculate_cagr(self):
        assert calculate_cagr(100.0, 133.1, 3) == 10.0
        assert calculate_cagr(0.0, 100.0, 3) == 0.0
        assert calculate_cagr(-50.0, 100.0, 3) == 0.0
        assert calculate_cagr(100.0, 100.0, 0) == 0.0

    def test_validate_growth_triangle_coherent_and_decomposition(self):
        res = validate_growth_triangle(
            fclf_inicial=5300.0,
            taxas_crescimento=[5.0, 4.5, 4.0, 3.5, 3.0],
            cresc_perp=3.0,
            historico_fcf=[3700.0, 4600.0, 5300.0],
            market_share_dinamica="estavel",
            decomposicao_g1=(3.8, 0.5, 0.7),
            analise_competitiva="Triopólio disciplinado",
        )
        assert res.cagr_historico_pct == pytest.approx(19.68, abs=0.01)
        assert res.status_coerencia == "coerente"
        assert res.convergencia_perpetuidade is True
        assert res.alerta_base is None
        assert res.decomposicao_g1 is not None
        assert res.decomposicao_g1.soma == 5.0
        assert res.decomposicao_g1.g1_adotado == 5.0

    def test_validate_growth_triangle_acceleration_and_base_deviation_alerts(self):
        res = validate_growth_triangle(
            fclf_inicial=150.0,
            taxas_crescimento=[10.0, 8.0, 6.0],
            cresc_perp=3.0,
            historico_fcf=[95.0, 100.0, 105.0],
        )
        assert res.status_coerencia == "alerta_aceleracao"
        assert res.alerta_base is not None
        assert res.convergencia_perpetuidade is False

    def test_validate_growth_triangle_g1_decomposition_mismatch_raises(self):
        with pytest.raises(ValueError, match="decomposição de g1"):
            validate_growth_triangle(
                fclf_inicial=1000.0,
                taxas_crescimento=[8.0, 6.0, 4.5],
                cresc_perp=3.5,
                decomposicao_g1=(3.5, 1.0, 0.5),
                validar_soma_g1=True,
            )

    def test_validate_growth_triangle_j_curve_and_empty_rates(self):
        # Curva J (validar_soma_g1=False) não deve falhar com decomposicao_g1
        res_j = validate_growth_triangle(
            fclf_inicial=-500.0,
            taxas_crescimento=[0.0, 0.0, 166.67],
            cresc_perp=3.5,
            decomposicao_g1=(3.5, 1.5, 1.0),
            validar_soma_g1=False,
        )
        assert res_j.decomposicao_g1 is not None
        assert res_j.decomposicao_g1.soma == 6.0

        res_empty = validate_growth_triangle(
            fclf_inicial=100.0,
            taxas_crescimento=[],
            cresc_perp=3.5,
        )
        assert res_empty.convergencia_perpetuidade is False
        assert res_empty.status_coerencia == "nao_informado"
