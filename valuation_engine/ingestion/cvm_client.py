"""Cliente HTTP e cache local para ZIPs oficiais (DFP e ITR) da CVM."""

import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CACHE_DIR = PROJECT_ROOT / "data" / "cvm_cache"

CVM_BASE_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"


def ensure_cvm_zip(
    doc_type: str,
    year: int,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    force_download: bool = False,
) -> Path | None:
    """Garante que o arquivo ZIP da CVM (`dfp` ou `itr`) para o `year` está em cache local."""
    doc_upper = doc_type.upper()
    doc_lower = doc_type.lower()
    if doc_upper not in ("DFP", "ITR"):
        raise ValueError(f"Tipo de documento inválido para CVM: {doc_type}")

    cache_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"{doc_lower}_cia_aberta_{year}.zip"
    zip_path = cache_dir / zip_name

    if zip_path.exists() and zip_path.stat().st_size > 100 and not force_download:
        return zip_path

    url = f"{CVM_BASE_URL}/{doc_upper}/DADOS/{zip_name}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "ValuationApp-CVMFetcher/1.0"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = resp.read()
            if len(data) > 100:
                zip_path.write_bytes(data)
                return zip_path
    except (urllib.error.URLError, TimeoutError, OSError):
        if zip_path.exists() and zip_path.stat().st_size > 100:
            return zip_path
        return None
    return None
