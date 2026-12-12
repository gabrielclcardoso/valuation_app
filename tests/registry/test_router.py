"""Testes unitários do roteador de metodologias de valuation da B3."""

from valuation_engine.routing import RouteDecision, route_company


class TestRouter:
    def test_known_tickers_route_to_canonical_models(self):
        cases = [
            ("ITUB4", "gordon_ddm"),
            ("BBAS3", "gordon_ddm"),
            ("BBSE3", "gordon_ddm"),
            ("CXSE3", "gordon_ddm"),
            ("ITSA4", "sotp_holding"),
            ("BRAP4", "sotp_holding"),
            ("SAUD3", "saude_ans"),
            ("ODPV3", "saude_ans"),
            ("SAPR4", "dcf_fcff"),
            ("WEGE3", "dcf_fcff"),
            ("HAPV3", "dcf_fcff"),
            ("RDOR3", "dcf_fcff"),
            ("TUPY3", "dcf_fcff"),
            ("SLCE3", "dcf_fcff"),
            ("OIBR3", "dcf_fcff"),
        ]
        for ticker, expected_model in cases:
            decision = route_company(ticker)
            assert isinstance(decision, RouteDecision)
            assert decision.ticker == ticker
            assert decision.modelo_recomendado == expected_model
            assert decision.metodologia
            assert decision.justificativa

    def test_anti_false_positive_rules(self):
        assert route_company("INTB3", "Segurança Eletrônica").modelo_recomendado == "dcf_fcff"
        assert route_company("B3SA3", "Serviços Financeiros").modelo_recomendado == "dcf_fcff"
        assert route_company("NEOE3", "Holding do Setor Elétrico").modelo_recomendado == "dcf_fcff"
        assert route_company("NOVO3", "Equipamentos de Segurança Patrimonial").modelo_recomendado == "dcf_fcff"
        assert route_company("ELEC3", "Holding de Energia Elétrica").modelo_recomendado == "dcf_fcff"
        assert route_company("SANE3", "Holding de Saneamento").modelo_recomendado == "dcf_fcff"

    def test_unknown_ticker_sector_routing_and_normalization(self):
        dec_bank = route_company("  novo3 ", "Banco Digital")
        assert dec_bank.ticker == "NOVO3"
        assert dec_bank.modelo_recomendado == "gordon_ddm"

        assert route_company("NOVO3", "Resseguradora e Previdência").modelo_recomendado == "gordon_ddm"
        assert route_company("NOVO3", "Holding de Participações").modelo_recomendado == "sotp_holding"
        assert route_company("NOVO3", "Operadora de Saúde Suplementar").modelo_recomendado == "saude_ans"
        assert route_company("NOVO3", "Siderurgia e Mineração").modelo_recomendado == "dcf_fcff"
        assert route_company("NOVO3", "").modelo_recomendado == "dcf_fcff"

    def test_no_legacy_cli_references_in_route_decision(self):
        for ticker, setor in [
            ("SAPR4", ""),
            ("ITUB4", ""),
            ("ITSA4", ""),
            ("SAUD3", ""),
        ]:
            dumped = route_company(ticker, setor).model_dump()
            assert set(dumped.keys()) == {"ticker", "modelo_recomendado", "metodologia", "justificativa"}
            serialized = " ".join(str(v) for v in dumped.values())
            assert "valuation_cli" not in serialized
            assert "--" not in serialized
