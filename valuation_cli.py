#!/usr/bin/env python3
"""CLI Schema-First para Valuation Fundamentalista de Ações Brasileiras (B3).

Subcomandos:
- prepare:  Extração contábil determinística CVM (DFP/ITR) + fatiamento cirúrgico de PDFs locais
- route:    Triagem e recomendação de metodologia canônica para qualquer ticker/setor
- schema:   Emissão do JSON Schema Pydantic v2 para os contratos de entrada (e WACC)
- wacc:     Cálculo determinístico de Rf nominal (Fisher), Ke (CAPM) e WACC
- validate: Pré-validação em Modo Cego (recência, normalização, guardrails e triângulo de crescimento)
- run:      Execução completa do pipeline SSOT, gravação de JSON canônico e impressão do dossiê cego
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from valuation_engine import (  # noqa: E402
    DCFInput,
    FinancialsInput,
    HoldingInput,
    SaudeInput,
    ValuationRequest,
    WACCInput,
    calculate_wacc,
    format_blind_dossier,
    format_cvm_markdown,
    format_pdf_slices_markdown,
    format_validation_report,
    prepare_company_dossier,
    route_company,
    run_valuation,
    save_valuation_json,
    validate_valuation_request,
)

SCHEMA_MODELS: dict[str, type[BaseModel]] = {
    "dcf_fcff": DCFInput,
    "gordon_ddm": FinancialsInput,
    "sotp_holding": HoldingInput,
    "saude_ans": SaudeInput,
    "wacc": WACCInput,
}

_REQUEST_ADAPTER: TypeAdapter[ValuationRequest] = TypeAdapter(ValuationRequest)


def build_parser() -> argparse.ArgumentParser:
    """Constrói e retorna o ArgumentParser da CLI schema-first."""
    parser = argparse.ArgumentParser(
        prog="valuation_cli.py",
        description="Valuation Engine B3 — CLI Schema-First (SSOT Python)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. PREPARE
    prep_p = subparsers.add_parser(
        "prepare",
        help="Extrair dados contábeis estruturados da CVM (DFP/ITR) e fatiar PDFs locais em reports/",
    )
    prep_p.add_argument(
        "--ticker",
        required=True,
        help="Ticker da ação (ex: TIMS3, SAPR4, ITUB4, ITSA4, CXSE3)",
    )
    prep_p.add_argument(
        "--ano-dfp",
        type=int,
        default=None,
        help="Ano do DFP base na CVM (padrão: ano anterior)",
    )
    prep_p.add_argument(
        "--ano-itr",
        type=int,
        default=None,
        help="Ano do ITR na CVM (padrão: ano atual)",
    )
    prep_p.add_argument(
        "--trimestre",
        type=int,
        choices=[1, 2, 3, 4],
        default=None,
        help="Trimestre específico do ITR (1 a 4)",
    )
    prep_p.add_argument(
        "--sem-pdf",
        action="store_true",
        default=False,
        help="Pular extração cirúrgica de PDFs locais",
    )
    prep_p.add_argument(
        "--out-json",
        default=None,
        help="Salvar PreparedDossier completo em arquivo JSON (opcional)",
    )

    # 2. ROUTE
    route_p = subparsers.add_parser(
        "route",
        help="Identificar metodologia canônica recomendada para o ticker ou setor",
    )
    route_p.add_argument(
        "--ticker",
        required=True,
        help="Ticker da ação (ex: SAPR4, ITUB4, ITSA4, SAUD3)",
    )
    route_p.add_argument(
        "--setor",
        default="",
        help="Setor da empresa (opcional)",
    )

    # 3. SCHEMA
    schema_p = subparsers.add_parser(
        "schema",
        help="Imprimir JSON Schema Pydantic v2 vivo dos modelos de entrada",
    )
    schema_p.add_argument(
        "model",
        nargs="?",
        choices=list(SCHEMA_MODELS.keys()),
        default=None,
        help="Modelo específico (se omitido, imprime todos os 5 schemas)",
    )

    # 4. WACC
    wacc_p = subparsers.add_parser(
        "wacc",
        help="Calcular Rf nominal (Fisher), Ke (CAPM) e WACC nominal",
    )
    wacc_p.add_argument("--ntnb", type=float, required=True, help="Taxa real da NTN-B 10a (%% a.a.)")
    wacc_p.add_argument("--ipca", type=float, default=3.5, help="Inflação esperada IPCA (%% a.a.)")
    wacc_p.add_argument("--beta", type=float, required=True, help="Beta setorial vinculante")
    wacc_p.add_argument("--erp", type=float, default=5.5, help="Equity Risk Premium (%% a.a.)")
    wacc_p.add_argument("--spread-estatal", type=float, default=0.0, help="Spread estatal (%% a.a.)")
    wacc_p.add_argument("--kd-bruto", type=float, default=None, help="Custo bruto da dívida (%% a.a.)")
    wacc_p.add_argument("--aliquota-ir", type=float, default=34.0, help="Alíquota IR/CSLL (%%)")
    wacc_p.add_argument("--equity-ratio", type=float, default=100.0, help="Proporção E/(D+E) em %% (entre 0 e 100)")

    # 5. VALIDATE
    val_p = subparsers.add_parser(
        "validate",
        help="Executar pré-validação em Modo Cego (sem calcular preços, EV, Equity ou NAV)",
    )
    val_p.add_argument(
        "spec",
        nargs="?",
        default=None,
        help="Caminho para arquivo JSON com ValuationRequest",
    )
    val_p.add_argument(
        "--stdin",
        action="store_true",
        default=False,
        help="Ler JSON de ValuationRequest a partir da entrada padrão (stdin)",
    )

    # 6. RUN
    run_p = subparsers.add_parser(
        "run",
        help="Executar valuation completo, salvar ValuationResult JSON e imprimir dossiê cego",
    )
    run_p.add_argument(
        "spec",
        nargs="?",
        default=None,
        help="Caminho para arquivo JSON com ValuationRequest",
    )
    run_p.add_argument(
        "--stdin",
        action="store_true",
        default=False,
        help="Ler JSON de ValuationRequest a partir da entrada padrão (stdin)",
    )
    run_p.add_argument(
        "--out",
        default=None,
        help="Caminho de saída do JSON (padrão: valuations/<TICKER>_valuation.json)",
    )

    return parser


def _read_spec_text(spec_path: str | None, use_stdin: bool) -> str:
    if use_stdin and spec_path is not None:
        raise ValueError("Informe apenas o arquivo JSON ou '--stdin', nunca ambos simultaneamente.")
    if not use_stdin and spec_path is None:
        raise ValueError("É obrigatório informar o caminho do arquivo '<spec.json>' ou '--stdin'.")
    if use_stdin:
        return sys.stdin.read()
    path = Path(spec_path)  # type: ignore[arg-type]
    return path.read_text(encoding="utf-8")


def _parse_request(raw_json: str) -> ValuationRequest:
    if not raw_json.strip():
        raise ValueError("Entrada JSON vazia para ValuationRequest.")
    return _REQUEST_ADAPTER.validate_json(raw_json)


def _cmd_prepare(args: argparse.Namespace) -> int:
    dossier = prepare_company_dossier(
        ticker=args.ticker,
        ano_dfp=args.ano_dfp,
        ano_itr=args.ano_itr,
        trimestre_itr=args.trimestre,
        include_pdfs=not args.sem_pdf,
    )
    print(format_cvm_markdown(dossier.cvm))
    if dossier.pdfs_locais is not None:
        print()
        print(format_pdf_slices_markdown(dossier.pdfs_locais))

    if args.out_json:
        out_p = Path(args.out_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(dossier.model_dump_json(indent=2), encoding="utf-8")
        print(f"\n[OK] Dossiê bruto salvo em: {out_p}")
    return 0


def _cmd_route(args: argparse.Namespace) -> int:
    decision = route_company(ticker=args.ticker, setor=args.setor)
    print("\n" + "=" * 60)
    print(f" TRIAGEM METODOLÓGICA: {decision.ticker}")
    print("=" * 60)
    print(f"• Modelo Recomendado: {decision.modelo_recomendado}")
    print(f"• Metodologia: {decision.metodologia}")
    print(f"• Schema JSON: valuation_cli.py schema {decision.modelo_recomendado}")
    print(f"• Fundamento: {decision.justificativa}")
    print("=" * 60 + "\n")
    return 0


def _cmd_schema(args: argparse.Namespace) -> int:
    if args.model is not None:
        payload = SCHEMA_MODELS[args.model].model_json_schema()
    else:
        payload = {name: cls.model_json_schema() for name, cls in SCHEMA_MODELS.items()}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _cmd_wacc(args: argparse.Namespace) -> int:
    if args.equity_ratio < 0.0 or args.equity_ratio > 100.0:
        raise ValueError("equity_ratio deve estar entre 0 e 100 (%).")
    wacc_in = WACCInput(
        ntnb_real=args.ntnb,
        ipca=args.ipca,
        beta=args.beta,
        erp=args.erp,
        spread_estatal=args.spread_estatal,
        kd_bruto=args.kd_bruto,
        aliquota_ir=args.aliquota_ir,
        equity_ratio=args.equity_ratio / 100.0,
    )
    result = calculate_wacc(wacc_in)
    print(result.model_dump_json(indent=2))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    raw_json = _read_spec_text(args.spec, args.stdin)
    req = _parse_request(raw_json)
    report = validate_valuation_request(req)
    print(format_validation_report(report))
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    raw_json = _read_spec_text(args.spec, args.stdin)
    req = _parse_request(raw_json)
    result = run_valuation(req)
    out_path = save_valuation_json(result, args.out)
    print(format_blind_dossier(result, out_path))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada principal da CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    handlers = {
        "prepare": _cmd_prepare,
        "route": _cmd_route,
        "schema": _cmd_schema,
        "wacc": _cmd_wacc,
        "validate": _cmd_validate,
        "run": _cmd_run,
    }
    try:
        return handlers[args.command](args)
    except (ValidationError, ValueError, FileNotFoundError, OSError, json.JSONDecodeError) as exc:
        print(f"ERRO [{args.command}]: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
