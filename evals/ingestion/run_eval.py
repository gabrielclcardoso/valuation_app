"""Offline benchmark runner for valuation_engine ingestion, PDF slicing, and dossier markdown."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from evals.ingestion.schema import (  # noqa: E402
    CaseScore,
    CheckResult,
    CvmFieldAssertion,
    CvmInvariant,
    EvalSummary,
    IngestionEvalCase,
    LayerScore,
    SplitSummary,
)
from valuation_engine.ingestion.prepare import prepare_company_dossier  # noqa: E402
from valuation_engine.io.dossier_markdown import (  # noqa: E402
    format_cvm_markdown,
    format_pdf_slices_markdown,
)
from valuation_engine.routing.router import route_company  # noqa: E402

CASES_DIR = Path(__file__).resolve().parent / "cases"


def resolve_dotted_path(obj: Any, dotted_path: str) -> tuple[bool, Any]:
    """Resolve a dotted path across Pydantic models, dicts, and lists."""
    curr = obj
    for part in dotted_path.split("."):
        if curr is None:
            return False, None
        if isinstance(curr, dict):
            if part in curr:
                curr = curr[part]
            else:
                return False, None
        elif isinstance(curr, BaseModel):
            if hasattr(curr, part):
                curr = getattr(curr, part)
            else:
                return False, None
        elif isinstance(curr, (list, tuple)):
            try:
                idx = int(part)
                curr = curr[idx]
            except (ValueError, IndexError):
                return False, None
        else:
            if hasattr(curr, part):
                curr = getattr(curr, part)
            else:
                return False, None
    return True, curr


def _layer_score(checks: list[CheckResult]) -> LayerScore:
    total = len(checks)
    passed = sum(1 for c in checks if c.passed)
    pct = round((passed / total * 100.0) if total > 0 else 100.0, 1)
    return LayerScore(passed=passed, total=total, pct=pct)


def _eval_field_assertion(cvm: Any, assertion: CvmFieldAssertion) -> CheckResult:
    found, actual = resolve_dotted_path(cvm, assertion.path)
    exp = assertion.expected

    if not found:
        return CheckResult(
            layer="cvm",
            name=f"field:{assertion.path}",
            passed=False,
            actual="<MISSING>",
            expected=repr(exp),
            note=assertion.note,
        )

    if isinstance(exp, (int, float)) and not isinstance(exp, bool):
        if not isinstance(actual, (int, float)) or isinstance(actual, bool) or math.isnan(actual):
            passed = False
        else:
            rel_tol = assertion.rel_tol if assertion.rel_tol is not None else 0.0
            abs_tol = assertion.abs_tol if assertion.abs_tol is not None else 0.0
            if assertion.rel_tol is None and assertion.abs_tol is None:
                rel_tol = 0.005
                abs_tol = 0.01
            passed = math.isclose(float(actual), float(exp), rel_tol=rel_tol, abs_tol=abs_tol)
        tol_desc = []
        if assertion.rel_tol is not None:
            tol_desc.append(f"rel={assertion.rel_tol}")
        if assertion.abs_tol is not None:
            tol_desc.append(f"abs={assertion.abs_tol}")
        tol_str = f" ({', '.join(tol_desc)})" if tol_desc else ""
        return CheckResult(
            layer="cvm",
            name=f"field:{assertion.path}",
            passed=passed,
            actual=actual,
            expected=f"{exp}{tol_str}",
            note=assertion.note,
        )

    return CheckResult(
        layer="cvm",
        name=f"field:{assertion.path}",
        passed=(actual == exp),
        actual=actual,
        expected=repr(exp),
        note=assertion.note,
    )


def _eval_invariant(cvm: Any, inv: CvmInvariant) -> CheckResult:
    found, actual = resolve_dotted_path(cvm, inv.path)
    if not found:
        return CheckResult(
            layer="cvm",
            name=f"inv:{inv.name}",
            passed=False,
            actual="<MISSING>",
            expected=f"{inv.op} {inv.value if inv.value is not None else ''}".strip(),
            note=inv.note,
        )

    op = inv.op
    val = inv.value
    passed = False
    if op == "not_none":
        passed = actual is not None
    elif op == "eq":
        passed = actual == val
    elif op == "ne":
        passed = actual != val
    elif isinstance(actual, (int, float)) and isinstance(val, (int, float)):
        if op == "gt":
            passed = actual > val
        elif op == "ge":
            passed = actual >= val
        elif op == "lt":
            passed = actual < val
        elif op == "le":
            passed = actual <= val

    exp_str = "not None" if op == "not_none" else f"{op} {val}"
    return CheckResult(
        layer="cvm",
        name=f"inv:{inv.name}",
        passed=passed,
        actual=actual,
        expected=exp_str,
        note=inv.note,
    )


def evaluate_case(case: IngestionEvalCase) -> CaseScore:
    """Run deterministic routing, CVM+PDF preparation, and markdown formatting for one case."""
    route_decision = route_company(case.ticker)
    include_pdfs = bool(case.pdf_assertions and case.pdf_assertions.expect_pdf_found)
    dossier = prepare_company_dossier(
        ticker=case.ticker,
        ano_dfp=case.ano_dfp,
        ano_itr=case.ano_itr,
        trimestre_itr=case.trimestre_itr,
        include_pdfs=include_pdfs,
        reference_year=case.reference_year,
    )

    cvm_md = format_cvm_markdown(dossier.cvm)
    pdf_md = format_pdf_slices_markdown(dossier.pdfs_locais) if dossier.pdfs_locais else ""

    checks: list[CheckResult] = []

    # 1. Route check
    route_checks = [
        CheckResult(
            layer="route",
            name="modelo_esperado",
            passed=(route_decision.modelo_recomendado == case.modelo_esperado),
            actual=route_decision.modelo_recomendado,
            expected=case.modelo_esperado,
        )
    ]
    checks.extend(route_checks)

    # 2. CVM checks
    cvm_checks: list[CheckResult] = []
    for assertion in case.cvm_assertions:
        cvm_checks.append(_eval_field_assertion(dossier.cvm, assertion))
    for inv in case.cvm_invariants:
        cvm_checks.append(_eval_invariant(dossier.cvm, inv))
    checks.extend(cvm_checks)

    # 3. PDF checks
    pdf_checks: list[CheckResult] = []
    matched_pdfs = dossier.pdfs_locais.matched_pdfs_count if dossier.pdfs_locais else 0
    truncated_slices = 0
    if dossier.pdfs_locais:
        for doc in dossier.pdfs_locais.documents:
            for sl in doc.slices:
                if "linhas omitidas" in sl.trecho:
                    truncated_slices += 1

    if case.pdf_assertions is not None:
        pa = case.pdf_assertions
        if pa.expect_pdf_found:
            pdf_checks.append(
                CheckResult(
                    layer="pdf",
                    name="pdf_found",
                    passed=(matched_pdfs >= 1),
                    actual=matched_pdfs,
                    expected=">= 1",
                )
            )
            if pa.max_matched_pdfs is not None:
                matched_names = (
                    [d.filename for d in dossier.pdfs_locais.documents]
                    if dossier.pdfs_locais
                    else []
                )
                pdf_checks.append(
                    CheckResult(
                        layer="pdf",
                        name="no_cross_company_pdf_match",
                        passed=(matched_pdfs <= pa.max_matched_pdfs),
                        actual=f"{matched_pdfs} {matched_names}",
                        expected=f"<= {pa.max_matched_pdfs}",
                    )
                )

            all_slices_text = (
                "\n".join(
                    sl.trecho
                    for doc in dossier.pdfs_locais.documents
                    for sl in doc.slices
                )
                if dossier.pdfs_locais
                else ""
            )
            for fact in pa.required_facts:
                if not fact.required:
                    continue
                matched = bool(re.search(fact.pattern, all_slices_text, re.IGNORECASE))
                pdf_checks.append(
                    CheckResult(
                        layer="pdf",
                        name=f"fact:{fact.name}",
                        passed=matched,
                        actual="matched" if matched else "missing_in_slices",
                        expected=f"regex /{fact.pattern}/i",
                        note=fact.note,
                    )
                )

            pdf_checks.append(
                CheckResult(
                    layer="pdf",
                    name="max_pdf_chars",
                    passed=(len(pdf_md) <= pa.max_pdf_chars),
                    actual=len(pdf_md),
                    expected=f"<= {pa.max_pdf_chars}",
                )
            )
            if pa.max_truncated_slices is not None:
                pdf_checks.append(
                    CheckResult(
                        layer="pdf",
                        name="max_truncated_slices",
                        passed=(truncated_slices <= pa.max_truncated_slices),
                        actual=truncated_slices,
                        expected=f"<= {pa.max_truncated_slices}",
                    )
                )
        else:
            pdf_checks.append(
                CheckResult(
                    layer="pdf",
                    name="pdf_skipped",
                    passed=True,
                    actual="skipped",
                    expected="expect_pdf_found=False",
                )
            )
        checks.extend(pdf_checks)

    # 4. Markdown checks
    md_checks: list[CheckResult] = []
    ma = case.markdown_assertions
    for sub in ma.must_contain:
        ok = sub in cvm_md
        md_checks.append(
            CheckResult(
                layer="markdown",
                name=f"must_contain:{sub}",
                passed=ok,
                actual="present" if ok else "missing",
                expected=f"contains '{sub}'",
            )
        )
    for sub in ma.must_not_contain:
        ok = sub not in cvm_md
        md_checks.append(
            CheckResult(
                layer="markdown",
                name=f"must_not_contain:{sub}",
                passed=ok,
                actual="absent" if ok else "present",
                expected=f"omits '{sub}'",
            )
        )
    md_checks.append(
        CheckResult(
            layer="markdown",
            name="max_cvm_chars",
            passed=(len(cvm_md) <= ma.max_cvm_chars),
            actual=len(cvm_md),
            expected=f"<= {ma.max_cvm_chars}",
        )
    )
    checks.extend(md_checks)

    return CaseScore(
        ticker=case.ticker,
        split=case.split,
        modelo_esperado=case.modelo_esperado,
        modelo_obtido=route_decision.modelo_recomendado,
        cvm_chars=len(cvm_md),
        pdf_chars=len(pdf_md),
        matched_pdfs=matched_pdfs,
        truncated_slices=truncated_slices,
        route_score=_layer_score(route_checks),
        cvm_score=_layer_score(cvm_checks),
        pdf_score=_layer_score(pdf_checks) if case.pdf_assertions is not None else None,
        markdown_score=_layer_score(md_checks),
        total_score=_layer_score(checks),
        checks=checks,
    )


def load_cases(split: str, ticker_filter: str | None = None) -> list[IngestionEvalCase]:
    splits = ["dev", "held_out"] if split == "all" else [split]
    cases: list[IngestionEvalCase] = []
    for sp in splits:
        sp_dir = CASES_DIR / sp
        if not sp_dir.exists():
            continue
        for fp in sorted(sp_dir.glob("*.json")):
            case = IngestionEvalCase.model_validate_json(fp.read_text(encoding="utf-8"))
            if ticker_filter and case.ticker.upper() != ticker_filter.strip().upper():
                continue
            cases.append(case)
    return cases


def summarize_scores(case_scores: list[CaseScore]) -> EvalSummary:
    splits_out: list[SplitSummary] = []
    by_split: dict[str, list[CaseScore]] = {}
    for cs in case_scores:
        by_split.setdefault(cs.split, []).append(cs)

    for sp in ("dev", "held_out"):
        items = by_split.get(sp, [])
        if not items:
            continue
        avg_total = round(sum(i.total_score.pct for i in items) / len(items), 1)
        avg_cvm = round(sum(i.cvm_score.pct for i in items) / len(items), 1)
        pdf_items = [i.pdf_score.pct for i in items if i.pdf_score is not None]
        avg_pdf = round(sum(pdf_items) / len(pdf_items), 1) if pdf_items else None
        avg_md = round(sum(i.markdown_score.pct for i in items) / len(items), 1)
        splits_out.append(
            SplitSummary(
                split=sp,
                cases_count=len(items),
                avg_total_pct=avg_total,
                avg_cvm_pct=avg_cvm,
                avg_pdf_pct=avg_pdf,
                avg_markdown_pct=avg_md,
            )
        )

    dev_sum = next((s for s in splits_out if s.split == "dev"), None)
    held_sum = next((s for s in splits_out if s.split == "held_out"), None)
    gap_pp = None
    warn = False
    if dev_sum and held_sum:
        gap_pp = round(dev_sum.avg_total_pct - held_sum.avg_total_pct, 1)
        warn = gap_pp > 10.0

    all_passed = all(c.passed for cs in case_scores for c in cs.checks)
    return EvalSummary(
        cases=case_scores,
        splits=splits_out,
        overfitting_gap_pp=gap_pp,
        overfitting_warning=warn,
        all_passed=all_passed,
    )


def _fmt_layer(ls: LayerScore | None) -> str:
    if ls is None:
        return "N/A"
    return f"{ls.passed}/{ls.total} ({ls.pct:.0f}%)"


def print_scorecard(summary: EvalSummary, verbose: bool = False) -> None:
    header = (
        f"{'Ticker':<7} {'Split':<9} {'Model':<13} {'Route':<11} "
        f"{'CVM':<14} {'PDF':<14} {'Markdown':<14} {'Total':<14}"
    )
    print(header)
    print("-" * len(header))
    for cs in summary.cases:
        print(
            f"{cs.ticker:<7} {cs.split:<9} {cs.modelo_esperado:<13} "
            f"{_fmt_layer(cs.route_score):<11} {_fmt_layer(cs.cvm_score):<14} "
            f"{_fmt_layer(cs.pdf_score):<14} {_fmt_layer(cs.markdown_score):<14} "
            f"{_fmt_layer(cs.total_score):<14}"
        )

    print("\nSplit Averages:")
    for sp in summary.splits:
        pdf_str = f"{sp.avg_pdf_pct:.1f}%" if sp.avg_pdf_pct is not None else "N/A"
        print(
            f"  {sp.split:<9} (n={sp.cases_count}): Total={sp.avg_total_pct:.1f}% | "
            f"CVM={sp.avg_cvm_pct:.1f}% | PDF={pdf_str} | Markdown={sp.avg_markdown_pct:.1f}%"
        )

    if summary.overfitting_gap_pp is not None:
        flag = " [WARNING: dev - held_out > 10pp]" if summary.overfitting_warning else ""
        print(f"\nGeneralization Gap (dev - held_out): {summary.overfitting_gap_pp:+.1f} pp{flag}")

    if verbose:
        print("\nFailed Checks:")
        any_fail = False
        for cs in summary.cases:
            fails = [c for c in cs.checks if not c.passed]
            if not fails:
                continue
            any_fail = True
            print(f"\n[{cs.ticker} | {cs.split}]")
            for f in fails:
                note = f" — {f.note}" if f.note else ""
                print(f"  FAIL ({f.layer}) {f.name}: actual={f.actual!r}, expected={f.expected}{note}")
        if not any_fail:
            print("  None — all checks passed.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run offline valuation_engine ingestion benchmarks.")
    parser.add_argument("--split", choices=["dev", "held_out", "all"], default="dev")
    parser.add_argument("--ticker", type=str, default=None)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any check fails.")
    args = parser.parse_args(argv)

    cases = load_cases(args.split, ticker_filter=args.ticker)
    if not cases:
        print(f"No evaluation cases found for split={args.split!r}, ticker={args.ticker!r}.")
        return 1

    scores = [evaluate_case(c) for c in cases]
    summary = summarize_scores(scores)
    print_scorecard(summary, verbose=args.verbose)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(summary.model_dump_json(indent=2), encoding="utf-8")

    if args.strict and not summary.all_passed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
