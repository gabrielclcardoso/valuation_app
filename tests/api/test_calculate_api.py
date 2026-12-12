"""Testes dos endpoints FastAPI SSOT em routers/calculate.py."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import app
from security import get_current_user_id


@pytest.fixture
def unauth_client():
    app.dependency_overrides.clear()
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_client():
    app.dependency_overrides[get_current_user_id] = lambda: 1
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


class TestAuthGuards:
    def test_calculate_endpoints_require_auth(self, unauth_client: TestClient):
        resp_calc = unauth_client.post(
            "/api/calculate",
            json={
                "modelo": "dcf_fcff",
                "ticker": "SAPR4",
                "fclf_inicial": 600.0,
                "taxas_crescimento": [5.0, 4.0],
                "wacc": 12.0,
                "cresc_perp": 3.0,
                "num_acoes": 1000.0,
            },
        )
        assert resp_calc.status_code == 401

        resp_wacc = unauth_client.post(
            "/api/calculate/wacc",
            json={"ntnb_real": 6.0, "beta": 0.8},
        )
        assert resp_wacc.status_code == 401

        resp_route = unauth_client.get("/api/route/SAPR4")
        assert resp_route.status_code == 401


class TestCalculateEndpoint:
    def test_calculate_dcf_fcff_without_audit_succeeds(self, auth_client: TestClient):
        payload = {
            "modelo": "dcf_fcff",
            "ticker": "sapr4",
            "ntnb": 6.0,
            "fclf_inicial": 600.0,
            "taxas_crescimento": [6.0, 5.0, 4.0],
            "wacc": 12.0,
            "cresc_perp": 3.0,
            "divida": {
                "divida_financeira_liquida": 2000.0,
                "passivos_contingentes": 1000.0,
                "pct_contingencia_dedutivel": 100.0,
                "outros_passivos": 500.0,
            },
            "num_acoes": 1000.0,
            "margem_seguranca": 20.0,
            "dpa_projetado": 0.50,
        }
        resp = auth_client.post("/api/calculate", json=payload)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["ticker"] == "SAPR4"
        assert data["modelo"] == "dcf_fcff"
        assert data["audit"] is None
        assert data["preco_justo"] > 0
        assert data["preco_teto"] < data["preco_justo"]
        assert len(data["projecoes"]) == 3
        assert len(data["cenarios"]) == 2
        assert data["bazin"] is not None
        assert data["detalhes"]["divida"]["divida_total_ajustada"] == 3160.0

    def test_calculate_gordon_ddm_succeeds(self, auth_client: TestClient):
        payload = {
            "modelo": "gordon_ddm",
            "ticker": "BBAS3",
            "tipo": "banco",
            "vpa": 30.0,
            "roe": 20.0,
            "ke": 14.0,
            "cresc_perp": 4.0,
            "payout": 40.0,
            "num_acoes": 2800.0,
        }
        resp = auth_client.post("/api/calculate", json=payload)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["modelo"] == "gordon_ddm"
        assert data["preco_justo"] == 48.0
        assert data["preco_teto"] == 38.4
        assert data["detalhes"]["p_vp_justo_gordon"] == 1.6

    def test_calculate_sotp_holding_succeeds(self, auth_client: TestClient):
        payload = {
            "modelo": "sotp_holding",
            "ticker": "ITSA4",
            "ntnb": 6.0,
            "participacoes": [
                {
                    "nome": "Itaú Unibanco",
                    "ticker": "ITUB4",
                    "quantidade_acoes": 3500.0,
                    "preco_mercado": 34.0,
                    "preco_justo_intrinseco": 40.0,
                    "dpa_esperado": 2.40,
                }
            ],
            "divida_liquida_holding": 3000.0,
            "num_acoes_holding": 10300.0,
            "desconto_holding_pct": 20.0,
            "despesas_adm_holding": 120.0,
            "ke_holding": 12.0,
            "pct_jcp": 50.0,
        }
        resp = auth_client.post("/api/calculate", json=payload)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["modelo"] == "sotp_holding"
        assert data["preco_justo"] > 0
        assert len(data["cenarios"]) == 2
        assert data["detalhes"]["participacoes"][0]["fonte_preco_intrinseco"] == "intrinseco_calculado"

    def test_calculate_saude_ans_succeeds(self, auth_client: TestClient):
        payload = {
            "modelo": "saude_ans",
            "ticker": "ODPV3",
            "ntnb": 6.0,
            "receita_liquida": 2000.0,
            "sinistralidade_mlr_pct": 70.0,
            "despesas_adm_comerciais_pct": 12.0,
            "ganhos_float": 40.0,
            "despesas_juros_fixa": 10.0,
            "exigencia_capital_ans_pct": 10.0,
            "payout_sustentavel_pct": 60.0,
            "ke": 13.0,
            "cresc_perp": 3.5,
            "taxas_crescimento_receita": [10.0, 8.0, 6.0],
            "num_acoes": 500.0,
            "divida_liquida": 2500.0,
        }
        resp = auth_client.post("/api/calculate", json=payload)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["modelo"] == "saude_ans"
        assert data["preco_justo"] > 0
        assert data["detalhes"]["divida_liquida_deduzida_mi"] == 0.0
        assert data["detalhes"]["retencao_reserva_solvencia_ans_mi"] == 18.18
        assert len(data["projecoes"]) == 3

    def test_calculate_domain_errors_return_422(self, auth_client: TestClient):
        # WACC <= g_perp
        resp_wacc = auth_client.post(
            "/api/calculate",
            json={
                "modelo": "dcf_fcff",
                "ticker": "WEGE3",
                "fclf_inicial": 100.0,
                "taxas_crescimento": [5.0],
                "wacc": 3.0,
                "cresc_perp": 3.0,
                "num_acoes": 100.0,
                "ntnb": -2.0,
            },
        )
        assert resp_wacc.status_code == 422

        # Telecom sem expurgo de IFRS 16
        resp_tel = auth_client.post(
            "/api/calculate",
            json={
                "modelo": "dcf_fcff",
                "ticker": "VIVT3",
                "fclf_inicial": 1000.0,
                "taxas_crescimento": [4.0, 3.0],
                "wacc": 12.0,
                "cresc_perp": 3.0,
                "num_acoes": 1000.0,
            },
        )
        assert resp_tel.status_code == 422
        assert "IFRS 16" in resp_tel.json()["detail"]

        # Holding sem preço intrínseco nem valuation_ref
        resp_hold = auth_client.post(
            "/api/calculate",
            json={
                "modelo": "sotp_holding",
                "ticker": "ITSA4",
                "participacoes": [
                    {
                        "nome": "Investida",
                        "ticker": "ITUB4",
                        "quantidade_acoes": 100.0,
                        "preco_mercado": 30.0,
                    }
                ],
                "divida_liquida_holding": 0.0,
                "num_acoes_holding": 100.0,
            },
        )
        assert resp_hold.status_code == 422

    def test_calculate_missing_or_invalid_blind_ref_returns_422_not_500(
        self, auth_client: TestClient, tmp_path: Path
    ):
        missing_path = tmp_path / "non_existent_valuation.json"
        resp_missing = auth_client.post(
            "/api/calculate",
            json={
                "modelo": "sotp_holding",
                "ticker": "ITSA4",
                "participacoes": [
                    {
                        "nome": "Itaú Unibanco",
                        "ticker": "ITUB4",
                        "quantidade_acoes": 100.0,
                        "preco_mercado": 34.0,
                        "valuation_ref": {"valuation_json_path": str(missing_path)},
                    }
                ],
                "divida_liquida_holding": 0.0,
                "num_acoes_holding": 100.0,
            },
        )
        assert resp_missing.status_code == 422
        assert "valuation_ref" in resp_missing.json()["detail"]

        bad_json = tmp_path / "invalid.json"
        bad_json.write_text("{corrupted", encoding="utf-8")
        resp_bad = auth_client.post(
            "/api/calculate",
            json={
                "modelo": "sotp_holding",
                "ticker": "ITSA4",
                "participacoes": [
                    {
                        "nome": "Itaú Unibanco",
                        "ticker": "ITUB4",
                        "quantidade_acoes": 100.0,
                        "preco_mercado": 34.0,
                        "valuation_ref": {"valuation_json_path": str(bad_json)},
                    }
                ],
                "divida_liquida_holding": 0.0,
                "num_acoes_holding": 100.0,
            },
        )
        assert resp_bad.status_code == 422
        assert "valuation_ref" in resp_bad.json()["detail"]


class TestWaccAndRouteEndpoints:
    def test_calculate_wacc_success_and_422(self, auth_client: TestClient):
        resp_ok = auth_client.post(
            "/api/calculate/wacc",
            json={
                "ntnb_real": 6.5,
                "ipca": 3.5,
                "beta": 0.5,
                "erp": 5.5,
                "spread_estatal": 1.0,
                "kd_bruto": 12.0,
                "aliquota_ir": 34.0,
                "equity_ratio": 0.5,
            },
        )
        assert resp_ok.status_code == 200, resp_ok.text
        data = resp_ok.json()
        assert data["rf_nominal"] == 10.2275
        assert data["kd_liquido"] == 7.92
        assert data["wacc"] > 0

        resp_err = auth_client.post(
            "/api/calculate/wacc",
            json={
                "ntnb_real": 6.5,
                "beta": 0.5,
                "equity_ratio": 0.5,
            },
        )
        assert resp_err.status_code == 422
        assert "kd_bruto" in resp_err.json()["detail"]

    def test_route_company(self, auth_client: TestClient):
        r1 = auth_client.get("/api/route/itub4")
        assert r1.status_code == 200
        assert r1.json()["ticker"] == "ITUB4"
        assert r1.json()["modelo_recomendado"] == "gordon_ddm"

        r2 = auth_client.get("/api/route/itsa4")
        assert r2.status_code == 200
        assert r2.json()["modelo_recomendado"] == "sotp_holding"

        r3 = auth_client.get("/api/route/saud3")
        assert r3.status_code == 200
        assert r3.json()["modelo_recomendado"] == "saude_ans"

        r4 = auth_client.get("/api/route/sapr4")
        assert r4.status_code == 200
        assert r4.json()["modelo_recomendado"] == "dcf_fcff"

        r5 = auth_client.get("/api/route/xxxx3", params={"setor": "Operadora de Saúde"})
        assert r5.status_code == 200
        assert r5.json()["modelo_recomendado"] == "saude_ans"
