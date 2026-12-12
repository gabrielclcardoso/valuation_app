"""Persistência e leitura de arquivos JSON canônicos de ValuationResult."""

from pathlib import Path

from valuation_engine.schemas.outputs import ValuationResult


def save_valuation_json(
    result: ValuationResult,
    output_path: str | Path | None = None,
) -> Path:
    """Salva o ValuationResult em JSON padronizado (default: valuations/<TICKER>_valuation.json)."""
    ticker = result.ticker.strip().upper() or "VALUATION"
    if output_path is not None:
        out_file = Path(output_path)
    else:
        out_file = Path("valuations") / f"{ticker}_valuation.json"

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return out_file


def load_valuation_json(path: str | Path) -> ValuationResult:
    """Carrega e valida um ValuationResult canônico a partir de um arquivo JSON."""
    raw = Path(path).read_text(encoding="utf-8")
    return ValuationResult.model_validate_json(raw)
