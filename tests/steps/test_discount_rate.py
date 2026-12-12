"""Testes unitários para Fisher nominal, CAPM Ke e WACC."""

import pytest

from valuation_engine.schemas.common import WACCInput
from valuation_engine.steps.discount_rate import (
    calculate_ke_capm,
    calculate_wacc,
    fisher_nominal_rate,
)


class TestDiscountRate:
    def test_fisher_nominal_rate_exact_precision(self):
        assert fisher_nominal_rate(5.0, 3.5) == pytest.approx(8.675, abs=1e-9)
        assert fisher_nominal_rate(6.0, 3.5) == pytest.approx(9.71, abs=1e-9)
        assert fisher_nominal_rate(7.0, 3.5) == pytest.approx(10.745, abs=1e-9)

    def test_calculate_ke_capm(self):
        ke_priv = calculate_ke_capm(ntnb_real=6.0, beta=0.5, erp=5.5, ipca=3.5, spread_estatal=0.0)
        assert ke_priv == pytest.approx(9.71 + 2.75, abs=1e-9)

        ke_est = calculate_ke_capm(ntnb_real=6.0, beta=0.5, erp=5.5, ipca=3.5, spread_estatal=1.0)
        assert ke_est == pytest.approx(13.46, abs=1e-9)

    def test_calculate_wacc_unlevered(self):
        res = calculate_wacc(
            WACCInput(ntnb_real=6.0, ipca=3.5, beta=0.5, erp=5.5, spread_estatal=0.0, equity_ratio=1.0)
        )
        assert res.rf_nominal == 9.71
        assert res.ke == 12.46
        assert res.kd_liquido is None
        assert res.equity_ratio == 1.0
        assert res.debt_ratio == 0.0
        assert res.wacc == 12.46

    def test_calculate_wacc_levered(self):
        res = calculate_wacc(
            WACCInput(
                ntnb_real=6.5,
                ipca=3.5,
                beta=0.5,
                erp=5.5,
                spread_estatal=1.0,
                kd_bruto=12.0,
                aliquota_ir=34.0,
                equity_ratio=0.5,
            )
        )
        # rf_nom = 10.2275, ke = 13.9775 -> 13.98, kd_liq = 7.92, wacc = 0.5*13.9775 + 0.5*7.92 = 10.94875 -> 10.95
        assert res.rf_nominal == 10.2275
        assert res.ke == 13.98
        assert res.kd_liquido == 7.92
        assert res.equity_ratio == 0.5
        assert res.debt_ratio == 0.5
        assert res.wacc == 10.95

    def test_calculate_wacc_levered_without_kd_raises(self):
        with pytest.raises(ValueError, match="kd_bruto"):
            calculate_wacc(WACCInput(ntnb_real=6.0, beta=0.5, equity_ratio=0.6))

    def test_calculate_wacc_invalid_tax_rate_raises(self):
        with pytest.raises(ValueError, match="IR/CSLL"):
            calculate_wacc(WACCInput(ntnb_real=6.0, beta=0.5, aliquota_ir=120.0))
