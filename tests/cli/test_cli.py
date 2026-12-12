"""Testes unitários e de integração da CLI schema-first (`valuation_cli.py`)."""

from __future__ import annotations

import datetime
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest

import valuation_cli
from valuation_engine.io import load_valuation_json
from valuation_engine.schemas import (
    BalanceSheetSnapshot,
    CapitalStructure,
    CvmAccountingDossier,
    DCFHistoricalSummary,
    PdfDossier,
    PreparedDossier,
    WACCResult,
)

CURRENT_YEAR = datetime.datetime.now().year
RECENT_BASE_YEAR = CURRENT_YEAR - 1


def _dcf_spec(ticker: str = "SAPR4", **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "modelo": "dcf_fcff",
        "ticker": ticker,
        "ntnb": 6.5,
        "fclf_inicial": 600.0,
        "taxas_crescimento": [6.0, 5.0, 4.0],
        "wacc": 12.0,
        "cresc_perp": 3.5,
        "divida": {
            "divida_financeira_liquida": 2000.0,
            "passivos_contingentes": 100.0,
            "pct_contingencia_dedutivel": 100.0,
        },
        "num_acoes": 1000.0,
        "margem_seguranca": 20.0,
        "dpa_projetado": 0.50,
        "pct_jcp": 25.0,
        "growth_context": {
            "historico_fcf": [500.0, 550.0, 600.0],
            "market_share_dinamica": "monopolio_regulado",
            "decomposicao_g1": [3.5, 1.5, 1.0],
            "analise_competitiva": "Concessão regulada de saneamento.",
        },
        "audit": {
            "ano_base": RECENT_BASE_YEAR,
            "trimestre_itr": 3,
            "fonte_evidencia": "CVM DFP + ITR",
            "empresa": "Sanepar",
            "setor": "Saneamento",
            "justificativa": "Teste CLI DCF.",
        },
    }
    payload.update(overrides)
    return payload


def _financials_spec(ticker: str = "ITUB4") -> dict[str, object]:
    return {
        "modelo": "gordon_ddm",
        "ticker": ticker,
        "tipo": "banco",
        "ntnb": 6.5,
        "vpa": 20.0,
        "roe": 20.0,
        "ke": 13.5,
        "cresc_perp": 3.5,
        "payout": 50.0,
        "taxas_crescimento_dpa": [8.0, 7.0, 6.0, 5.0, 4.0],
        "num_acoes": 9800.0,
        "margem_seguranca": 20.0,
        "pct_jcp": 30.0,
        "audit": {
            "ano_base": RECENT_BASE_YEAR,
            "trimestre_itr": 3,
            "fonte_evidencia": "CVM DFP + ITR",
            "empresa": "Itaú Unibanco",
            "setor": "Bancos",
            "justificativa": "Teste CLI Financials.",
        },
    }


def _saude_spec(ticker: str = "ODPV3") -> dict[str, object]:
    return {
        "modelo": "saude_ans",
        "ticker": ticker,
        "ntnb": 6.5,
        "receita_liquida": 2000.0,
        "sinistralidade_mlr_pct": 70.0,
        "despesas_adm_comerciais_pct": 12.0,
        "ganhos_float": 40.0,
        "despesas_juros_fixa": 10.0,
        "exigencia_capital_ans_pct": 10.0,
        "payout_sustentavel_pct": 60.0,
        "ke": 13.5,
        "cresc_perp": 3.5,
        "taxas_crescimento_receita": [7.0, 6.0, 5.0, 4.0, 3.5],
        "num_acoes": 500.0,
        "margem_seguranca": 20.0,
        "audit": {
            "ano_base": RECENT_BASE_YEAR,
            "trimestre_itr": 3,
            "fonte_evidencia": "CVM DFP + ITR",
            "empresa": "Odontoprev",
            "setor": "Saúde Suplementar",
            "justificativa": "Teste CLI Saúde ANS.",
        },
    }


class TestParserAndRoute:
    def test_build_parser_has_exact_six_subcommands(self):
        parser = valuation_cli.build_parser()
        subparsers_action = next(
            a for a in parser._actions if isinstance(a, valuation_cli.argparse._SubParsersAction)
        )
        assert set(subparsers_action.choices.keys()) == {
            "prepare",
            "route",
            "schema",
            "wacc",
            "validate",
            "run",
        }

    def test_route_known_and_sector_fallback(self, capsys: pytest.CaptureFixture[str]):
        rc = valuation_cli.main(["route", "--ticker", "SAPR4"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "SAPR4" in out
        assert "dcf_fcff" in out
        assert "--fco" not in out

        rc2 = valuation_cli.main(["route", "--ticker", "NOVO3", "--setor", "Banco Digital"])
        assert rc2 == 0
        out2 = capsys.readouterr().out
        assert "NOVO3" in out2
        assert "gordon_ddm" in out2


class TestSchemaAndWacc:
    @pytest.mark.parametrize(
        ("model_name", "expected_field"),
        [
            ("dcf_fcff", "fcff_componentes"),
            ("gordon_ddm", "vpa"),
            ("sotp_holding", "participacoes"),
            ("saude_ans", "sinistralidade_mlr_pct"),
            ("wacc", "ntnb_real"),
        ],
    )
    def test_schema_individual_models(
        self,
        model_name: str,
        expected_field: str,
        capsys: pytest.CaptureFixture[str],
    ):
        rc = valuation_cli.main(["schema", model_name])
        assert rc == 0
        parsed = json.loads(capsys.readouterr().out)
        assert "properties" in parsed
        assert expected_field in parsed["properties"]

    def test_schema_all_models_when_omitted(self, capsys: pytest.CaptureFixture[str]):
        rc = valuation_cli.main(["schema"])
        assert rc == 0
        parsed = json.loads(capsys.readouterr().out)
        assert set(parsed.keys()) == {
            "dcf_fcff",
            "gordon_ddm",
            "sotp_holding",
            "saude_ans",
            "wacc",
        }
        for schema_obj in parsed.values():
            assert "properties" in schema_obj

    def test_wacc_calculation_and_validation_error(self, capsys: pytest.CaptureFixture[str]):
        rc = valuation_cli.main(
            [
                "wacc",
                "--ntnb",
                "6.5",
                "--ipca",
                "3.5",
                "--beta",
                "0.5",
                "--erp",
                "5.5",
                "--spread-estatal",
                "1.0",
                "--kd-bruto",
                "12.0",
                "--aliquota-ir",
                "34.0",
                "--equity-ratio",
                "50.0",
            ]
        )
        assert rc == 0
        res = WACCResult.model_validate_json(capsys.readouterr().out)
        assert res.rf_nominal == 10.2275
        assert res.ke == 13.98
        assert res.kd_liquido == 7.92
        assert res.wacc == 10.95
        assert res.equity_ratio == 0.5
        assert res.debt_ratio == 0.5

        # Alavancado sem --kd-bruto deve retornar código não-zero e erro no stderr
        rc_err = valuation_cli.main(
            ["wacc", "--ntnb", "6.5", "--beta", "0.5", "--equity-ratio", "50.0"]
        )
        assert rc_err != 0
        captured = capsys.readouterr()
        assert "kd_bruto" in captured.err

    def test_wacc_equity_ratio_percentage_scale_and_bounds(self, capsys: pytest.CaptureFixture[str]):
        # Default equity_ratio = 100.0 (desalavancado: equity_ratio=1.0, debt_ratio=0.0)
        rc_default = valuation_cli.main(
            ["wacc", "--ntnb", "6.5", "--ipca", "3.5", "--beta", "0.5", "--erp", "5.5", "--spread-estatal", "1.0"]
        )
        assert rc_default == 0
        res_default = WACCResult.model_validate_json(capsys.readouterr().out)
        assert res_default.equity_ratio == 1.0
        assert res_default.debt_ratio == 0.0
        assert res_default.wacc == res_default.ke

        # "100" -> equity_ratio=1.0, debt_ratio=0.0
        rc_100 = valuation_cli.main(
            ["wacc", "--ntnb", "6.5", "--ipca", "3.5", "--beta", "0.5", "--equity-ratio", "100"]
        )
        assert rc_100 == 0
        res_100 = WACCResult.model_validate_json(capsys.readouterr().out)
        assert res_100.equity_ratio == 1.0
        assert res_100.debt_ratio == 0.0

        # "50" -> equity_ratio=0.5, debt_ratio=0.5
        rc_50 = valuation_cli.main(
            [
                "wacc",
                "--ntnb",
                "6.5",
                "--ipca",
                "3.5",
                "--beta",
                "0.5",
                "--kd-bruto",
                "12.0",
                "--aliquota-ir",
                "34.0",
                "--equity-ratio",
                "50",
            ]
        )
        assert rc_50 == 0
        res_50 = WACCResult.model_validate_json(capsys.readouterr().out)
        assert res_50.equity_ratio == 0.5
        assert res_50.debt_ratio == 0.5

        # "0" -> equity_ratio=0.0, debt_ratio=1.0
        rc_0 = valuation_cli.main(
            [
                "wacc",
                "--ntnb",
                "6.5",
                "--ipca",
                "3.5",
                "--beta",
                "0.5",
                "--kd-bruto",
                "12.0",
                "--aliquota-ir",
                "34.0",
                "--equity-ratio",
                "0",
            ]
        )
        assert rc_0 == 0
        res_0 = WACCResult.model_validate_json(capsys.readouterr().out)
        assert res_0.equity_ratio == 0.0
        assert res_0.debt_ratio == 1.0
        assert res_0.wacc == res_0.kd_liquido

        # Invalid out-of-range values: -1 and 101
        for bad_ratio in ("-1", "101"):
            rc_bad = valuation_cli.main(
                ["wacc", "--ntnb", "6.5", "--beta", "0.5", "--equity-ratio", bad_ratio]
            )
            assert rc_bad != 0
            assert capsys.readouterr().err != ""


class TestValidateAndRunBlindMode:
    def test_validate_stdin_dcf_has_zero_prices_or_ev_leak(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        spec = _dcf_spec()
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(spec)))

        rc = valuation_cli.main(["validate", "--stdin"])
        assert rc == 0
        out = capsys.readouterr().out

        assert "VALIDAÇÃO PRÉ-CÁLCULO (MODO CEGO): SAPR4 (dcf_fcff)" in out
        assert "Decomposição da Taxa g1" in out
        assert "Nenhum Preço Justo, Preço Teto, EV, Equity, NAV ou múltiplo calculado" in out
        for forbidden in (
            "preco_justo",
            "preco_teto",
            "enterprise_value",
            "equity_value",
            "preco_teto_bazin_6pct",
            "preco_teto_bazin_8pct",
        ):
            assert forbidden not in out

    def test_run_stdin_and_file_save_json_and_print_blind_dossier(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        # 1. Run DCF via --stdin --out
        dcf_out = tmp_path / "SAPR4_valuation.json"
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(_dcf_spec())))
        rc = valuation_cli.main(["run", "--stdin", "--out", str(dcf_out)])
        assert rc == 0
        out = capsys.readouterr().out
        assert dcf_out.exists()

        loaded = load_valuation_json(dcf_out)
        assert loaded.ticker == "SAPR4"
        assert loaded.modelo == "dcf_fcff"
        assert loaded.bazin is not None

        assert "VALUATION REGISTRADO: SAPR4" in out
        assert "[Preservado no JSON para Modo Cego]" in out
        assert str(dcf_out) in out
        forbidden = [
            f"{loaded.preco_justo:.2f}",
            f"{loaded.preco_teto:.2f}",
            f"{loaded.detalhes.enterprise_value:,.2f}",  # type: ignore[union-attr]
            f"{loaded.detalhes.equity_value:,.2f}",  # type: ignore[union-attr]
            f"{loaded.bazin.preco_teto_bazin_6pct:.2f}",
            f"{loaded.bazin.preco_teto_bazin_8pct:.2f}",
        ]
        for val in forbidden:
            assert val not in out, f"Vazamento de Modo Cego no stdout de run: {val}"

        # 2. Run Financials via file
        fin_spec_path = tmp_path / "itub4_spec.json"
        fin_out = tmp_path / "ITUB4_valuation.json"
        fin_spec_path.write_text(json.dumps(_financials_spec()), encoding="utf-8")
        rc_fin = valuation_cli.main(["run", str(fin_spec_path), "--out", str(fin_out)])
        assert rc_fin == 0
        out_fin = capsys.readouterr().out
        loaded_fin = load_valuation_json(fin_out)
        assert loaded_fin.modelo == "gordon_ddm"
        assert f"{loaded_fin.preco_justo:.2f}" not in out_fin
        assert f"{loaded_fin.preco_teto:.2f}" not in out_fin

        # 3. Validate + Run Holding SOTP with BlindValuationRef (valuation_ref)
        holding_spec = {
            "modelo": "sotp_holding",
            "ticker": "ITSA4",
            "ntnb": 6.5,
            "participacoes": [
                {
                    "nome": "Itaú Unibanco",
                    "ticker": "ITUB4",
                    "quantidade_acoes": 3500.0,
                    "preco_mercado": 34.0,
                    "valuation_ref": {"valuation_json_path": str(fin_out)},
                    "dpa_esperado": 2.40,
                }
            ],
            "divida_liquida_holding": 3000.0,
            "num_acoes_holding": 10300.0,
            "despesas_adm_holding": 120.0,
            "ke_holding": 13.5,
            "audit": {
                "ano_base": RECENT_BASE_YEAR,
                "trimestre_itr": 3,
                "fonte_evidencia": "CVM DFP + ITR",
                "empresa": "Itaúsa",
                "setor": "Holdings",
            },
        }
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(holding_spec)))
        rc_h_val = valuation_cli.main(["validate", "--stdin"])
        assert rc_h_val == 0
        out_h_val = capsys.readouterr().out
        assert "VALIDAÇÃO PRÉ-CÁLCULO (MODO CEGO): ITSA4 (sotp_holding)" in out_h_val
        assert f"{loaded_fin.preco_justo:.2f}" not in out_h_val

        h_out = tmp_path / "ITSA4_valuation.json"
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(holding_spec)))
        rc_h_run = valuation_cli.main(["run", "--stdin", "--out", str(h_out)])
        assert rc_h_run == 0
        out_h_run = capsys.readouterr().out
        loaded_h = load_valuation_json(h_out)
        assert loaded_h.detalhes.participacoes[0].preco_justo_intrinseco == loaded_fin.preco_justo  # type: ignore[union-attr]
        assert f"{loaded_fin.preco_justo:.2f}" not in out_h_run
        assert f"{loaded_h.preco_justo:.2f}" not in out_h_run

        # 4. Run Saúde ANS via --stdin
        saude_out = tmp_path / "ODPV3_valuation.json"
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(_saude_spec())))
        rc_s = valuation_cli.main(["run", "--stdin", "--out", str(saude_out)])
        assert rc_s == 0
        out_s = capsys.readouterr().out
        loaded_s = load_valuation_json(saude_out)
        assert loaded_s.modelo == "saude_ans"
        assert f"{loaded_s.preco_justo:.2f}" not in out_s

    def test_run_blind_mode_displays_contingent_only_tax_shield_pct_without_price_leak(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        cpfe_like = _dcf_spec(
            ticker="CPFE3",
            fclf_inicial=5000.0,
            divida={
                "divida_financeira_liquida": 33404.80,
                "passivos_contingentes": 1697.35,
                "pct_contingencia_dedutivel": 80.71,
                "passivos_regulatorios": 549.43,
                "aliquota_ir_csll": 34.0,
            },
        )
        out_path = tmp_path / "CPFE3_dryrun.json"
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(cpfe_like)))
        rc = valuation_cli.main(["run", "--stdin", "--out", str(out_path)])
        assert rc == 0
        out = capsys.readouterr().out
        assert out_path.exists()

        assert "Benefício Fiscal Efetivo de 27.4%" in out
        assert "38.4%" not in out

        loaded = load_valuation_json(out_path)
        assert loaded.bazin is not None
        for forbidden in (
            f"{loaded.preco_justo:.2f}",
            f"{loaded.preco_teto:.2f}",
            f"{loaded.detalhes.enterprise_value:,.2f}",  # type: ignore[union-attr]
            f"{loaded.detalhes.equity_value:,.2f}",  # type: ignore[union-attr]
            f"{loaded.bazin.preco_teto_bazin_6pct:.2f}",
            f"{loaded.bazin.preco_teto_bazin_8pct:.2f}",
        ):
            assert forbidden not in out, f"Vazamento de Modo Cego no stdout de run: {forbidden}"


class TestCliErrorHandling:
    def test_bad_json_returns_nonzero_and_stderr(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        monkeypatch.setattr("sys.stdin", io.StringIO("{not valid json"))
        rc = valuation_cli.main(["validate", "--stdin"])
        assert rc != 0
        assert "ERRO [validate]" in capsys.readouterr().err

    def test_validation_error_missing_required_field(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"modelo": "dcf_fcff", "ticker": "SAPR4"})))
        rc = valuation_cli.main(["run", "--stdin"])
        assert rc != 0
        assert "ERRO [run]" in capsys.readouterr().err

    def test_value_error_from_guardrails_and_stale_audit(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ):
        stale = _dcf_spec(
            audit={
                "ano_base": CURRENT_YEAR - 3,
                "trimestre_itr": 4,
                "fonte_evidencia": "Antigo",
            }
        )
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(stale)))
        rc = valuation_cli.main(["validate", "--stdin"])
        assert rc != 0
        err = capsys.readouterr().err
        assert "TRAVA DE SEGURANÇA" in err

        no_audit = _dcf_spec(audit=None)
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(no_audit)))
        rc2 = valuation_cli.main(["run", "--stdin"])
        assert rc2 != 0
        assert "TRAVA DE SEGURANÇA" in capsys.readouterr().err

    def test_missing_or_conflicting_spec_source_and_missing_file(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        assert valuation_cli.main(["validate"]) != 0
        assert "ERRO [validate]" in capsys.readouterr().err

        spec_file = tmp_path / "spec.json"
        spec_file.write_text("{}", encoding="utf-8")
        assert valuation_cli.main(["run", str(spec_file), "--stdin"]) != 0
        assert "ERRO [run]" in capsys.readouterr().err

        assert valuation_cli.main(["run", str(tmp_path / "does_not_exist.json")]) != 0
        assert "ERRO [run]" in capsys.readouterr().err


class TestPrepareSubcommand:
    def test_prepare_with_mocked_dossier_and_out_json(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        fake_cvm = CvmAccountingDossier(
            ticker="SAPR4",
            cd_cvm="018627",
            cnpj_cia="76.484.013/0001-45",
            denom_cia="CIA SANEAMENTO DO PARANA - SANEPAR",
            ano_base_dfp=RECENT_BASE_YEAR,
            ano_itr=CURRENT_YEAR,
            trimestre_itr=1,
            capital_social=CapitalStructure(
                dt_refer=f"{CURRENT_YEAR}-03-31",
                versao=1,
                escala_acoes_detectada="UNIDADE",
                acoes_on_total_mi=500.0,
                acoes_pn_total_mi=1000.0,
                acoes_total_emitidas_mi=1500.0,
                acoes_tesouraria_mi=0.0,
                acoes_on_ex_tesouraria_mi=500.0,
                acoes_pn_ex_tesouraria_mi=1000.0,
                acoes_ex_tesouraria_mi=1500.0,
            ),
            balanco_itr_recente=BalanceSheetSnapshot(
                dt_refer=f"{CURRENT_YEAR}-03-31",
                dt_fim_exerc=f"{CURRENT_YEAR}-12-31",
                escopo="con",
                is_bank_schema=False,
                caixa_e_equivalentes_mi=500.0,
                aplicacoes_financeiras_cp_mi=100.0,
                caixa_total_liquidez_mi=600.0,
                divida_cp_ex_ifrs16_mi=200.0,
                divida_lp_ex_ifrs16_mi=1800.0,
                divida_bruta_ex_ifrs16_mi=2000.0,
                passivo_arrendamento_ifrs16_cp_mi=10.0,
                passivo_arrendamento_ifrs16_lp_mi=40.0,
                passivo_arrendamento_ifrs16_total_mi=50.0,
                divida_bruta_com_ifrs16_mi=2050.0,
                divida_liquida_ex_ifrs16_mi=1400.0,
                divida_liquida_com_ifrs16_mi=1450.0,
                provisoes_contingencias_cpc25_mi=150.0,
                provisoes_fiscais_mi=50.0,
                provisoes_trabalhistas_civeis_mi=100.0,
                pct_contingencia_dedutivel_cvm=66.67,
                passivo_atuarial_previdencia_mi=30.0,
                passivo_regulatorio_bruto_mi=0.0,
                ativo_regulatorio_bruto_mi=0.0,
                passivo_regulatorio_liquido_mi=0.0,
                patrimonio_liquido_consolidado_mi=5000.0,
                participacao_nao_controladores_mi=0.0,
                patrimonio_liquido_controlador_mi=5000.0,
                vpa_controlador_rs=3.3333,
            ),
            resumo_series_dcf=DCFHistoricalSummary(
                anos=[RECENT_BASE_YEAR - 1, RECENT_BASE_YEAR],
                historico_fcff_com_ifrs16_mi=[700.0, 770.0],
                cagr_fcff_com_ifrs16_pct=10.0,
                historico_fcff_ex_ifrs16_mi=[680.0, 750.0],
                cagr_fcff_ex_ifrs16_pct=10.29,
            ),
        )
        fake_pdf = PdfDossier(
            ticker="SAPR4",
            reports_dir="reports",
            matched_pdfs_count=0,
            documents=[],
        )
        fake_dossier = PreparedDossier(ticker="SAPR4", cvm=fake_cvm, pdfs_locais=fake_pdf)
        out_json = tmp_path / "prepared" / "sapr4.json"

        with patch("valuation_cli.prepare_company_dossier", return_value=fake_dossier) as mocked:
            rc = valuation_cli.main(
                [
                    "prepare",
                    "--ticker",
                    "SAPR4",
                    "--ano-dfp",
                    str(RECENT_BASE_YEAR),
                    "--trimestre",
                    "1",
                    "--out-json",
                    str(out_json),
                ]
            )

        assert rc == 0
        mocked.assert_called_once_with(
            ticker="SAPR4",
            ano_dfp=RECENT_BASE_YEAR,
            ano_itr=None,
            trimestre_itr=1,
            include_pdfs=True,
        )
        out = capsys.readouterr().out
        assert "DOSSIÊ CONTÁBIL CVM" in out
        assert "EXTRAÇÃO CIRÚRGICA DE PDFs LOCAIS" in out
        assert out_json.exists()
        reloaded = PreparedDossier.model_validate_json(out_json.read_text(encoding="utf-8"))
        assert reloaded == fake_dossier

        # Also check --sem-pdf skips PDF markdown
        fake_no_pdf = PreparedDossier(ticker="SAPR4", cvm=fake_cvm, pdfs_locais=None)
        with patch("valuation_cli.prepare_company_dossier", return_value=fake_no_pdf) as mocked_no_pdf:
            rc2 = valuation_cli.main(["prepare", "--ticker", "SAPR4", "--sem-pdf"])
        assert rc2 == 0
        mocked_no_pdf.assert_called_once_with(
            ticker="SAPR4",
            ano_dfp=None,
            ano_itr=None,
            trimestre_itr=None,
            include_pdfs=False,
        )
        out2 = capsys.readouterr().out
        assert "DOSSIÊ CONTÁBIL CVM" in out2
        assert "EXTRAÇÃO CIRÚRGICA DE PDFs LOCAIS" not in out2
