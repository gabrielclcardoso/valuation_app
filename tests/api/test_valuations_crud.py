"""Testes de persistência SQLite e CRUD em routers/valuations.py."""

from pathlib import Path

import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import app
from models import UserDB


@pytest.fixture
def isolated_db(tmp_path: Path):
    db_path = tmp_path / "test_valuations.db"
    test_engine = create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        pw_hash = bcrypt.hashpw(b"secret123", bcrypt.gensalt()).decode("utf-8")
        u1 = UserDB(nome="Usuário Um", username="user1", senha_hash=pw_hash)
        u2 = UserDB(nome="Usuário Dois", username="user2", senha_hash=pw_hash)
        db.add_all([u1, u2])
        db.commit()
    finally:
        db.close()

    def _override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides.clear()
    app.dependency_overrides[get_db] = _override_get_db
    yield TestingSessionLocal
    app.dependency_overrides.clear()
    test_engine.dispose()


def _login_client(username: str, password: str = "secret123") -> TestClient:
    client = TestClient(app)
    resp = client.post("/login", json={"username": username, "senha": password})
    assert resp.status_code == 200, resp.text
    return client


class TestValuationsCRUD:
    def test_valuations_require_auth(self, isolated_db):
        with TestClient(app) as client:
            assert client.get("/valuations").status_code == 401
            assert client.delete("/valuations/1").status_code == 401
            assert client.post("/valuations", json={}).status_code == 401

    def test_full_crud_roundtrip_all_models_and_user_isolation(self, isolated_db):
        with _login_client("user1") as c1, _login_client("user2") as c2:
            # 1. Calcula dois modelos via SSOT /api/calculate
            dcf_resp = c1.post(
                "/api/calculate",
                json={
                    "modelo": "dcf_fcff",
                    "ticker": "SAPR4",
                    "fclf_inicial": 600.0,
                    "taxas_crescimento": [6.0, 5.0, 4.0],
                    "wacc": 12.0,
                    "cresc_perp": 3.0,
                    "divida": {"divida_financeira_liquida": 2000.0},
                    "num_acoes": 1000.0,
                    "margem_seguranca": 20.0,
                },
            )
            assert dcf_resp.status_code == 200
            dcf_result = dcf_resp.json()

            gordon_resp = c1.post(
                "/api/calculate",
                json={
                    "modelo": "gordon_ddm",
                    "ticker": "BBAS3",
                    "vpa": 30.0,
                    "roe": 20.0,
                    "ke": 14.0,
                    "cresc_perp": 4.0,
                    "payout": 40.0,
                    "num_acoes": 2800.0,
                },
            )
            assert gordon_resp.status_code == 200
            gordon_result = gordon_resp.json()

            # 2. Salva ambos os valuations para user1
            save1 = c1.post(
                "/valuations",
                json={"ticker": "sapr4", "preco_atual": 5.20, "result": dcf_result},
            )
            assert save1.status_code == 200, save1.text
            rec1 = save1.json()
            assert rec1["ticker"] == "SAPR4"
            assert rec1["modelo"] == "dcf_fcff"
            assert rec1["preco_atual"] == 5.20
            assert rec1["preco_justo"] == dcf_result["preco_justo"]
            assert rec1["preco_teto"] == dcf_result["preco_teto"]
            assert rec1["margem_seguranca"] == dcf_result["margem_seguranca"]
            assert rec1["result"] == dcf_result
            assert "criado_em" in rec1

            save2 = c1.post(
                "/valuations",
                json={"ticker": "BBAS3", "preco_atual": 27.50, "result": gordon_result},
            )
            assert save2.status_code == 200, save2.text
            rec2 = save2.json()
            assert rec2["modelo"] == "gordon_ddm"
            assert rec2["result"] == gordon_result

            # 3. GET /valuations para user1 retorna ambos com payload completo intacto
            list1 = c1.get("/valuations")
            assert list1.status_code == 200
            items1 = list1.json()
            assert len(items1) == 2
            by_id = {item["id"]: item for item in items1}
            assert by_id[rec1["id"]]["result"] == dcf_result
            assert by_id[rec2["id"]]["result"] == gordon_result

            # 4. Isolamento entre usuários: user2 não vê nem pode excluir registros de user1
            list2 = c2.get("/valuations")
            assert list2.status_code == 200
            assert list2.json() == []

            forbidden_del = c2.delete(f"/valuations/{rec1['id']}")
            assert forbidden_del.status_code == 404
            assert forbidden_del.json()["detail"] == "Registo não encontrado."

            # Confirma que o registro de user1 ainda existe
            assert len(c1.get("/valuations").json()) == 2

            # 5. Exclusão pelo dono (user1)
            del_ok = c1.delete(f"/valuations/{rec1['id']}")
            assert del_ok.status_code == 200
            assert del_ok.json() == {"message": "Valuation eliminado."}

            del_again = c1.delete(f"/valuations/{rec1['id']}")
            assert del_again.status_code == 404

            remaining = c1.get("/valuations").json()
            assert len(remaining) == 1
            assert remaining[0]["id"] == rec2["id"]
