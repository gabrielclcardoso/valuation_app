"""Testes unitários para o passo transversal de Décio Bazin."""

import pytest

from valuation_engine.schemas.common import BazinInput
from valuation_engine.steps.bazin import calculate_bazin


class TestBazinStep:
    def test_standard_bazin_metrics(self):
        res = calculate_bazin(BazinInput(dpa=0.60, preco_teto_modelo=8.00))
        assert res is not None
        assert res.dpa_projetado == 0.60
        assert res.dpa_bruto == 0.60
        assert res.dpa_liquido == 0.60
        assert res.preco_teto_bazin_6pct == 10.00
        assert res.preco_teto_bazin_8pct == 7.50
        assert res.yield_on_cost_no_preco_teto_modelo == 7.50

    def test_zero_or_negative_dpa_returns_none(self):
        assert calculate_bazin(BazinInput(dpa=0.0, preco_teto_modelo=10.0)) is None
        assert calculate_bazin(BazinInput(dpa=-1.0, preco_teto_modelo=10.0)) is None

    def test_jcp_retention_and_custom_irrf(self):
        res_100 = calculate_bazin(
            BazinInput(dpa=1.00, preco_teto_modelo=10.00, pct_jcp=100.0, aliquota_irrf_jcp=15.0)
        )
        assert res_100 is not None
        assert res_100.dpa_liquido == 0.85
        assert res_100.preco_teto_bazin_6pct == round(0.85 / 0.06, 2)
        assert res_100.preco_teto_bazin_8pct == round(0.85 / 0.08, 2)

        res_50_custom = calculate_bazin(
            BazinInput(dpa=2.00, preco_teto_modelo=20.00, pct_jcp=50.0, aliquota_irrf_jcp=20.0)
        )
        assert res_50_custom is not None
        assert res_50_custom.dpa_liquido == 1.80
        assert res_50_custom.yield_on_cost_no_preco_teto_modelo == 9.0

    def test_zero_or_negative_model_ceiling_no_division_error(self):
        res = calculate_bazin(BazinInput(dpa=1.00, preco_teto_modelo=0.0, pct_jcp=150.0))
        assert res is not None
        assert res.dpa_liquido == pytest.approx(0.85)
        assert res.yield_on_cost_no_preco_teto_modelo == 0.0
