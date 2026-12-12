"""Testes unitários para normalização de fluxos FCFF, déficit de CapEx e truncagem de concessão."""

import pytest

from valuation_engine.schemas.inputs import (
    ConcessionConfig,
    DCFInput,
    FCFFComponents,
    TelecomGuardrailInput,
)
from valuation_engine.steps.normalization import (
    compute_capex_deficit,
    derive_fcff,
    resolve_dcf_cash_flows,
)


class TestNormalization:
    def test_derive_fcff_cpc03(self):
        # Com juros no FCO: 1000 + 200 * 0.66 - 400 = 732.0
        assert derive_fcff(fco=1000.0, capex_projetado=400.0, juros_pagos=200.0, juros_pagos_no_fco=True) == pytest.approx(732.0)
        # Sem juros no FCO: 1000 - 400 = 600.0
        assert derive_fcff(fco=1000.0, capex_projetado=-400.0, juros_pagos=200.0, juros_pagos_no_fco=False) == pytest.approx(600.0)

    def test_compute_capex_deficit(self):
        assert compute_capex_deficit(None, None) == (0.0, 0.0)
        assert compute_capex_deficit(1000.0, 1200.0, normalizar_capex_fluxo=True) == (0.0, 0.0)
        assert compute_capex_deficit(1000.0, 800.0, normalizar_capex_fluxo=True) == (200.0, 0.0)
        assert compute_capex_deficit(1000.0, 800.0, normalizar_capex_fluxo=False) == (200.0, 1000.0)

        with pytest.raises(ValueError, match="capex_projetado"):
            compute_capex_deficit(1000.0, None)

    def test_resolve_dcf_cash_flows_from_fcff_components_and_capex_priority(self):
        req = DCFInput(
            ticker="TIMS3",
            fcff_componentes=FCFFComponents(fco=10000.0, juros_pagos=1000.0, capex_projetado=4000.0),
            telecom=TelecomGuardrailInput(
                ifrs16_expurgado=True,
                capex_minimo_historico=4500.0,
                capex_projetado=4100.0,  # priorizado sobre fcff_componentes.capex_projetado
                normalizar_capex_fluxo=True,
            ),
            taxas_crescimento=[4.5, 4.0, 3.5],
            wacc=12.0,
            cresc_perp=3.5,
            num_acoes=2400.0,
        )
        norm = resolve_dcf_cash_flows(req)
        # fcff_base = 10000 + 660 - 4000 = 6660; deficit = 4500 - 4100 = 400; efetivo = 6260
        assert norm.capex_projetado_usado == 4100.0
        assert norm.deficit_capex == 400.0
        assert norm.provisao_queima_caixa == 0.0
        assert norm.fclf_inicial_efetivo == pytest.approx(6260.0)
        assert norm.is_j_curve is False
        assert norm.taxas_efetivas == [4.5, 4.0, 3.5]

    def test_resolve_dcf_cash_flows_j_curve_and_concession_truncation(self):
        req = DCFInput(
            ticker="SBSP3",
            fluxos_explicitos=[-500.0, -200.0, 300.0, 800.0, 1200.0],
            telecom=TelecomGuardrailInput(
                capex_minimo_historico=500.0,
                capex_projetado=400.0,
                normalizar_capex_fluxo=True,
            ),
            concessao=ConcessionConfig(prazo_concessao_anos=4, rab_indenizavel_mi=0.0),
            wacc=11.5,
            cresc_perp=3.5,
            num_acoes=683.5,
        )
        norm = resolve_dcf_cash_flows(req)
        assert norm.is_j_curve is True
        # Truncado para 4 anos e reduzido pelo déficit de CapEx (100.0)
        assert norm.fluxos_efetivos == [-600.0, -300.0, 200.0, 700.0]
        assert norm.fclf_inicial_efetivo == -600.0

    def test_resolve_dcf_cash_flows_growth_concession_truncation(self):
        req = DCFInput(
            ticker="CCRO3",
            fclf_inicial=1000.0,
            taxas_crescimento=[4.0, 4.0, 4.0, 4.0, 4.0],
            concessao=ConcessionConfig(prazo_concessao_anos=3),
            wacc=11.5,
            cresc_perp=3.5,
            num_acoes=1000.0,
        )
        norm = resolve_dcf_cash_flows(req)
        assert norm.taxas_efetivas == [4.0, 4.0, 4.0]

    def test_resolve_dcf_cash_flows_error_paths(self):
        # Curva J terminando <= 0
        with pytest.raises(ValueError, match="Curva J"):
            resolve_dcf_cash_flows(
                DCFInput(
                    ticker="TEST3",
                    fluxos_explicitos=[-100.0, 0.0],
                    wacc=12.0,
                    cresc_perp=3.5,
                    num_acoes=100.0,
                )
            )

        # fclf_inicial <= 0 no modo taxa de crescimento
        with pytest.raises(ValueError, match="estritamente positivo"):
            resolve_dcf_cash_flows(
                DCFInput(
                    ticker="TEST3",
                    fclf_inicial=0.0,
                    taxas_crescimento=[5.0],
                    wacc=12.0,
                    cresc_perp=3.5,
                    num_acoes=100.0,
                )
            )

        # Sem fclf_inicial e sem fcff_componentes
        with pytest.raises(ValueError, match="fclf_inicial"):
            resolve_dcf_cash_flows(
                DCFInput(
                    ticker="TEST3",
                    taxas_crescimento=[5.0],
                    wacc=12.0,
                    cresc_perp=3.5,
                    num_acoes=100.0,
                )
            )

        # Sem taxas_crescimento no modo taxa
        with pytest.raises(ValueError, match="taxas_crescimento"):
            resolve_dcf_cash_flows(
                DCFInput(
                    ticker="TEST3",
                    fclf_inicial=100.0,
                    taxas_crescimento=[],
                    wacc=12.0,
                    cresc_perp=3.5,
                    num_acoes=100.0,
                )
            )

        # Prazo concessão <= 0
        with pytest.raises(ValueError, match="prazo_concessao_anos"):
            resolve_dcf_cash_flows(
                DCFInput(
                    ticker="CCRO3",
                    fclf_inicial=100.0,
                    taxas_crescimento=[4.0],
                    concessao=ConcessionConfig(prazo_concessao_anos=0),
                    wacc=12.0,
                    cresc_perp=3.5,
                    num_acoes=100.0,
                )
            )
