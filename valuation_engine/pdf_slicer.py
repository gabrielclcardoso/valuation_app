"""Extrator Cirúrgico de PDFs (Releases de Resultados e Notas Explicativas ITR/DFP).

Substitui buscas manuais da LLM em PDFs de 200+ páginas por uma extração
determinística e cirúrgica:
- Em Releases de Resultados: extrai tabelas de Destaques Gerenciais, EBITDA Ajustado /
  EBITDA-AL, CapEx, Endividamento Gerencial, Guidance, RAB, ROE Recorrente, PDD/NPL e Sinistralidade.
- Em ITR / DFP: ignora demonstrações contábeis brutas (já extraídas via CVM) e fatia
  exclusivamente Notas Explicativas críticas (Provisões/Contingências CPC 25 por natureza
  tributária/trabalhista/cível, Custo da Dívida/Arrendamentos, Passivo Atuarial e Ativo/Passivo Regulatório).
"""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "reports"

# Aliases de nomes de arquivos em reports/ para cada prefixo de ticker
TICKER_PDF_ALIASES: Dict[str, List[str]] = {
    "BBAS": ["bbas", "banco do brasil", "bb "],
    "ITUB": ["itub", "itau unibanco", "itaú unibanco", "itau ", "itaú "],
    "ITSA": ["itsa", "itausa", "itaúsa"],
    "BBSE": ["bbse", "bb seguridade"],
    "CXSE": ["cxse", "caixa seguridade"],
    "CPFE": ["cpfe", "cpfl"],
    "SAPR": ["sapr", "sanepar"],
    "SBSP": ["sbsp", "sabesp"],
    "CSMG": ["csmg", "copasa"],
    "TIMS": ["tims", "tim ", "tim-", "tim."],
    "VIVT": ["vivt", "telefonica", "telefônica", "vivo"],
    "EGIE": ["egie", "engie"],
    "EQTL": ["eqtl", "equatorial"],
    "TAEE": ["taee", "taesa"],
    "ISAE": ["isae", "trpl", "isa energia", "cteep"],
    "CMIG": ["cmig", "cemig"],
    "CPLE": ["cple", "copel"],
    "RDOR": ["rdor", "rede d'or", "rede dor"],
    "HAPV": ["hapv", "hapvida"],
    "ODPV": ["odpv", "odontoprev"],
    "WEGE": ["wege", "weg"],
    "VALE": ["vale"],
    "PETR": ["petr", "petrobras"],
    "PRIO": ["prio"],
    "SUZB": ["suzb", "suzano"],
    "KLBN": ["klbn", "klabin"],
    "RENT": ["rent", "localiza"],
    "RAIL": ["rail", "rumo"],
    "B3SA": ["b3sa", "b3"],
}


def find_company_pdfs(
    ticker: str,
    denom_cia: str = "",
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> List[Dict[str, Any]]:
    """Localiza todos os PDFs em `reports/` pertencentes ao `ticker` e classifica-os
    em `RELEASE`, `ITR` ou `DFP`.
    """
    if not reports_dir.exists():
        return []

    clean_ticker = ticker.strip().upper()
    prefix = re.sub(r"\d+$", "", clean_ticker)
    aliases = list(TICKER_PDF_ALIASES.get(prefix, [prefix.lower(), clean_ticker.lower()]))
    if clean_ticker.lower() not in aliases:
        aliases.append(clean_ticker.lower())

    # Adicionar palavras-chave relevantes da denominação social (ex: SANEPAR, ITAUSA)
    stop_words = {
        "cia", "companhia", "s.a.", "s/a", "sa", "participacoes", "participações",
        "holding", "brasil", "brasileira", "nacional", "estado", "gerais", "servicos",
        "serviços", "energia", "saneamento", "telecomunicacoes", "telecomunicações",
    }
    for tok in re.split(r"[\s\-/]+", (denom_cia or "").lower()):
        tok_clean = re.sub(r"[^a-záàâãéêíóôõúç0-9]", "", tok)
        if len(tok_clean) >= 4 and tok_clean not in stop_words:
            aliases.append(tok_clean)

    matched_files: List[Dict[str, Any]] = []
    for pdf_path in sorted(reports_dir.glob("*.pdf")):
        fname_low = pdf_path.name.lower()
        # Evitar confundir "itau" com "itausa"
        if prefix == "ITUB" and ("itausa" in fname_low or "itaúsa" in fname_low or "itsa" in fname_low):
            continue

        is_match = False
        for al in aliases:
            if al.endswith(" ") or al.endswith("-") or al.endswith("."):
                if al in fname_low or fname_low.startswith(al.strip()) or fname_low.endswith(al.strip() + ".pdf"):
                    is_match = True
                    break
            else:
                # Match por fronteira de palavra ou substring clara
                pattern = rf"(^|[^a-z0-9]){re.escape(al)}([^a-z0-9]|$)"
                if re.search(pattern, fname_low):
                    is_match = True
                    break

        if not is_match:
            continue

        doc_kind = "OUTRO"
        if any(k in fname_low for k in ("release", "resultado", "earnings", "apresenta")):
            doc_kind = "RELEASE"
        elif "itr" in fname_low or re.search(r"[123]t\d{2}", fname_low):
            doc_kind = "ITR"
        elif "dfp" in fname_low or "12-31" in fname_low or re.search(r"4t\d{2}", fname_low):
            doc_kind = "DFP"

        matched_files.append({
            "path": pdf_path,
            "filename": pdf_path.name,
            "doc_kind": doc_kind,
            "size_kb": round(pdf_path.stat().st_size / 1024.0, 1),
        })

    # Ordenar priorizando RELEASE primeiro, depois ITR, depois DFP
    order_map = {"RELEASE": 0, "ITR": 1, "DFP": 2, "OUTRO": 3}
    matched_files.sort(key=lambda x: (order_map.get(x["doc_kind"], 9), x["filename"]))
    return matched_files


def extract_pdf_pages(pdf_path: Path) -> List[str]:
    """Extrai o texto de todas as páginas do PDF em uma única chamada rápida ao `pdftotext -layout`."""
    if not pdf_path.exists():
        return []
    pdftotext_bin = shutil.which("pdftotext")
    if not pdftotext_bin:
        return []

    try:
        proc = subprocess.run(
            [pdftotext_bin, "-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return []
        pages = proc.stdout.split("\x0c")
        # Remover última página vazia após o último form-feed
        if pages and not pages[-1].strip():
            pages.pop()
        return pages
    except (subprocess.SubprocessError, OSError):
        return []


def _clean_page_excerpt(text: str, max_lines: int = 55) -> str:
    """Remove linhas em branco excessivas e limita o trecho às linhas mais informativas."""
    raw_lines = text.splitlines()
    cleaned: List[str] = []
    blank_streak = 0
    for ln in raw_lines:
        stripped = ln.rstrip()
        if not stripped.strip():
            blank_streak += 1
            if blank_streak <= 1 and cleaned:
                cleaned.append("")
        else:
            blank_streak = 0
            cleaned.append(stripped)
    if len(cleaned) > max_lines:
        return "\n".join(cleaned[:max_lines]) + f"\n... [+{len(cleaned) - max_lines} linhas omitidas nesta página]"
    return "\n".join(cleaned)


def _slice_release_pages(pages: List[str], max_pages: int = 8) -> List[Dict[str, Any]]:
    """Seleciona cirurgicamente as páginas do Release de Resultados que contêm
    tabelas gerenciais (EBITDA-AL, CapEx, Dívida Líquida, Guidance, RAB, ROE Recorrente, PDD, Sinistralidade).
    """
    scored_pages: List[Tuple[int, int, List[str], str]] = []

    topic_rules = [
        ("EBITDA Ajustado / EBITDA-AL / FCOL", [r"ebitda[\s\-]*al\b", r"ebitda ajustado", r"ebitda normalizado", r"fcol\b", r"fluxo de caixa operacional livre"], 5),
        ("CapEx / Investimentos / Guidance", [r"\bcapex\b", r"investimentos", r"guidance", r"proje[çc][õo]es"], 4),
        ("Endividamento / Dívida Líquida / Alavancagem", [r"d[íi]vida l[íi]quida", r"endividamento", r"alavancagem", r"cronograma de amortiza", r"custo da d[íi]vida"], 5),
        ("Regulatório / RAB / Concessão", [r"base de remunera[çc][ãa]o", r"\brab\b", r"ativo financeiro setorial", r"passivo regulat[óo]rio", r"revis[ãa]o tarif[áa]ria"], 5),
        ("Bancos & Seguros (ROE / PDD / NPL / Sinistralidade)", [r"roe recorrente", r"roae", r"inadimpl[êe]ncia", r"[íi]ndice de cobertura", r"sinistralidade", r"[íi]ndice combinado", r"basileia"], 5),
        ("Holdings (SOTP / Portfólio / Desconto)", [r"soma das partes", r"\bsotp\b", r"desconto de holding", r"valor de mercado das investidas"], 5),
    ]

    for idx, page_text in enumerate(pages):
        page_num = idx + 1
        low = page_text.lower()
        # Ignorar páginas de sumário/índice com muitos pontilhados
        if low.count("....") >= 4 or len(low.strip()) < 150:
            continue

        # Verificar densidade numérica (tabelas gerenciais possuem vários números formatados)
        num_matches = len(re.findall(r"\b\d{1,3}(?:\.\d{3})+(?:,\d+)?\b|\b\d+,\d+%\b", page_text))
        if num_matches < 4:
            continue

        score = 0
        matched_topics: List[str] = []
        for topic_name, patterns, weight in topic_rules:
            hits = sum(1 for pat in patterns if re.search(pat, low))
            if hits > 0:
                score += hits * weight
                matched_topics.append(topic_name)

        if score >= 5:
            score += min(num_matches // 5, 6)
            scored_pages.append((score, page_num, matched_topics, page_text))

    scored_pages.sort(key=lambda x: (-x[0], x[1]))
    selected = sorted(scored_pages[:max_pages], key=lambda x: x[1])

    return [
        {
            "pagina": p_num,
            "score": sc,
            "topicos": topics,
            "trecho": _clean_page_excerpt(txt, max_lines=60),
        }
        for sc, p_num, topics, txt in selected
    ]


def _slice_itr_dfp_notes(pages: List[str], max_pages: int = 8) -> List[Dict[str, Any]]:
    """Fatia cirurgicamente APENAS as Notas Explicativas críticas de um ITR ou DFP:
    1. Provisões e Contingências (CPC 25) — abertura Fiscal, Trabalhista e Cível
    2. Empréstimos, Financiamentos, Debêntures e Arrendamentos (IFRS 16) — taxas e prazos
    3. Benefícios a Empregados / Passivo Atuarial (CPC 33)
    4. Ativos/Passivos Regulatórios, Setoriais e Concessão (RAB / VNR)
    """
    note_categories = [
        (
            "Nota Explicativa: Provisões e Contingências (Fiscal / Trabalhista / Cível - CPC 25)",
            [
                r"provis[õo]es para riscos",
                r"provis[õo]es fiscais,\s*trabalhistas",
                r"provis[õo]es c[íi]veis,\s*trabalhistas",
                r"conting[êe]ncias",
                r"processos judiciais e administrativos",
                r"perdas prov[áa]veis",
            ],
            [r"trabalhist", r"tribut[áa]ri|fisca", r"c[íi]ve"],
        ),
        (
            "Nota Explicativa: Empréstimos, Debêntures e Arrendamentos (IFRS 16 / Taxas)",
            [
                r"empr[ée]stimos,\s*financiamentos e deb[êe]ntures",
                r"passivos de arrendamento",
                r"arrendamento mercantil",
                r"cronograma de vencimento",
            ],
            [r"cdi", r"ipca", r"vencimento", r"taxa"],
        ),
        (
            "Nota Explicativa: Benefícios a Empregados / Passivo Atuarial",
            [
                r"benef[íi]cios a empregados",
                r"benef[íi]cios p[óo]s-emprego",
                r"plano de aposentadoria",
                r"assist[êe]ncia m[ée]dica",
                r"passivo atuarial",
            ],
            [r"atuarial", r"aposentadoria", r"benef[íi]cio definido"],
        ),
        (
            "Nota Explicativa: Ativos/Passivos Regulatórios e Concessão (RAB / VNR)",
            [
                r"passivo regulat[óo]rio",
                r"ativo financeiro setorial",
                r"passivo financeiro setorial",
                r"ativo financeiro da concess[ãa]o",
                r"ativo de contrato",
                r"base de remunera[çc][ãa]o regulat[óo]ria",
            ],
            [r"indeniza", r"concess[ãa]o", r"regulat[óo]rio", r"setorial"],
        ),
    ]

    candidates_by_cat: Dict[str, List[Tuple[int, int, str]]] = {cat[0]: [] for cat in note_categories}

    for idx, page_text in enumerate(pages):
        page_num = idx + 1
        # Pular as primeiras 5 páginas que costumam ser Sumário e Demonstrações Brutas
        if page_num <= 5:
            continue
        low = page_text.lower()
        if low.count("....") >= 4 or len(low.strip()) < 200:
            continue

        num_matches = len(re.findall(r"\b\d{1,3}(?:\.\d{3})+(?:,\d+)?\b", page_text))
        if num_matches < 3:
            continue

        for cat_name, primary_pats, secondary_pats in note_categories:
            p_hits = sum(1 for pat in primary_pats if re.search(pat, low))
            if p_hits == 0:
                continue
            s_hits = sum(1 for pat in secondary_pats if re.search(pat, low))
            if p_hits >= 1 and s_hits >= 1:
                score = p_hits * 4 + s_hits * 3 + min(num_matches // 6, 5)
                candidates_by_cat[cat_name].append((score, page_num, page_text))

    # Selecionar até 2 melhores páginas por categoria de Nota Explicativa
    selected_map: Dict[int, Dict[str, Any]] = {}
    for cat_name, items in candidates_by_cat.items():
        items.sort(key=lambda x: (-x[0], x[1]))
        for sc, p_num, txt in items[:2]:
            if p_num not in selected_map:
                selected_map[p_num] = {
                    "pagina": p_num,
                    "score": sc,
                    "topicos": [cat_name],
                    "trecho": _clean_page_excerpt(txt, max_lines=55),
                }
            else:
                if cat_name not in selected_map[p_num]["topicos"]:
                    selected_map[p_num]["topicos"].append(cat_name)

    results = sorted(selected_map.values(), key=lambda x: (-x["score"], x["pagina"]))[:max_pages]
    results.sort(key=lambda x: x["pagina"])
    return results


def slice_company_pdfs(
    ticker: str,
    denom_cia: str = "",
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> Dict[str, Any]:
    """Localiza e fatia cirurgicamente todos os PDFs da empresa em `reports/`."""
    found_pdfs = find_company_pdfs(ticker, denom_cia=denom_cia, reports_dir=reports_dir)
    documents_output: List[Dict[str, Any]] = []

    for doc in found_pdfs:
        pages = extract_pdf_pages(doc["path"])
        total_pages = len(pages)
        if doc["doc_kind"] == "RELEASE":
            slices = _slice_release_pages(pages, max_pages=8)
        else:
            slices = _slice_itr_dfp_notes(pages, max_pages=6)

        documents_output.append({
            "filename": doc["filename"],
            "doc_kind": doc["doc_kind"],
            "size_kb": doc["size_kb"],
            "total_pages": total_pages,
            "sliced_pages_count": len(slices),
            "slices": slices,
        })

    return {
        "ticker": ticker.strip().upper(),
        "reports_dir": str(reports_dir),
        "matched_pdfs_count": len(documents_output),
        "documents": documents_output,
    }


def format_pdf_slices_markdown(sliced_data: Dict[str, Any]) -> str:
    """Formata os recortes cirúrgicos dos PDFs em Markdown conciso para o agente."""
    lines: List[str] = []
    lines.append("=" * 80)
    lines.append(
        f" EXTRAÇÃO CIRÚRGICA DE PDFs LOCAIS (`reports/`) — {sliced_data['ticker']}"
    )
    lines.append("=" * 80)

    docs = sliced_data.get("documents") or []
    if not docs:
        lines.append(
            "\n- *Nenhum PDF correspondente ao ticker foi encontrado em `reports/`.*\n"
            "  *(Dica: Os dados contábeis societários já foram integralmente extraídos via CVM acima. "
            "Caso deseje indicadores gerenciais não-contábeis como EBITDA-AL ou Guidance, adicione o Release de Resultados em `reports/`)*."
        )
        return "\n".join(lines)

    lines.append(f"\nForam localizados **{len(docs)} arquivo(s) PDF** para `{sliced_data['ticker']}`:")
    for d in docs:
        lines.append(
            f"- `{d['filename']}` (Tipo: **{d['doc_kind']}** | Total: {d['total_pages']} págs. | "
            f"Recortadas cirurgicamente: **{d['sliced_pages_count']} págs.**)"
        )

    for d in docs:
        lines.append("\n" + "-" * 80)
        lines.append(f"### 📄 {d['filename']} ({d['doc_kind']} — {d['sliced_pages_count']}/{d['total_pages']} páginas extraídas)")
        lines.append("-" * 80)
        if not d["slices"]:
            lines.append("- *Nenhuma seção gerencial/nota crítica adicional destacada neste documento.*")
            continue
        for sl in d["slices"]:
            topics_str = " | ".join(sl["topicos"])
            lines.append(f"\n#### [Página {sl['pagina']}] {topics_str}")
            lines.append("```text")
            lines.append(sl["trecho"])
            lines.append("```")

    return "\n".join(lines)
