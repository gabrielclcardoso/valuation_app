"""Fatiador cirúrgico de páginas de Releases de Resultados e Notas Explicativas ITR/DFP."""

import re
from pathlib import Path

from valuation_engine.ingestion.pdf_extractor import (
    DEFAULT_REPORTS_DIR,
    extract_pdf_pages,
    find_company_pdfs,
)
from valuation_engine.schemas.ingestion import (
    PdfDocumentSlices,
    PdfDossier,
    PdfPageSlice,
)


def clean_page_excerpt(text: str, max_lines: int = 55) -> str:
    """Remove linhas em branco excessivas e limita o trecho às linhas mais informativas."""
    raw_lines = text.splitlines()
    cleaned: list[str] = []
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
        return (
            "\n".join(cleaned[:max_lines])
            + f"\n... [+{len(cleaned) - max_lines} linhas omitidas nesta página]"
        )
    return "\n".join(cleaned)


def slice_release_pages(pages: list[str], max_pages: int = 8) -> list[PdfPageSlice]:
    """Seleciona cirurgicamente as páginas do Release de Resultados que contêm
    tabelas gerenciais (EBITDA-AL, CapEx, Dívida Líquida, Guidance, RAB, ROE Recorrente, PDD, Sinistralidade).
    """
    scored_pages: list[tuple[int, int, list[str], str]] = []

    topic_rules = [
        (
            "EBITDA Ajustado / EBITDA-AL / FCOL",
            [
                r"ebitda[\s\-]*al\b",
                r"ebitda ajustado",
                r"ebitda normalizado",
                r"fcol\b",
                r"fluxo de caixa operacional livre",
            ],
            5,
        ),
        (
            "CapEx / Investimentos / Guidance",
            [r"\bcapex\b", r"investimentos", r"guidance", r"proje[çc][õo]es"],
            4,
        ),
        (
            "Endividamento / Dívida Líquida / Alavancagem",
            [
                r"d[íi]vida l[íi]quida",
                r"endividamento",
                r"alavancagem",
                r"cronograma de amortiza",
                r"custo da d[íi]vida",
            ],
            5,
        ),
        (
            "Regulatório / RAB / Concessão",
            [
                r"base de remunera[çc][ãa]o",
                r"\brab\b",
                r"ativo financeiro setorial",
                r"passivo regulat[óo]rio",
                r"revis[ãa]o tarif[áa]ria",
            ],
            5,
        ),
        (
            "Bancos & Seguros (ROE / PDD / NPL / Sinistralidade)",
            [
                r"roe recorrente",
                r"roae",
                r"inadimpl[êe]ncia",
                r"[íi]ndice de cobertura",
                r"sinistralidade",
                r"[íi]ndice combinado",
                r"basileia",
            ],
            5,
        ),
        (
            "Holdings (SOTP / Portfólio / Desconto)",
            [
                r"soma das partes",
                r"\bsotp\b",
                r"desconto de holding",
                r"valor de mercado das investidas",
            ],
            5,
        ),
    ]

    for idx, page_text in enumerate(pages):
        page_num = idx + 1
        low = page_text.lower()
        if low.count("....") >= 4 or len(low.strip()) < 150:
            continue

        num_matches = len(re.findall(r"\b\d{1,3}(?:\.\d{3})+(?:,\d+)?\b|\b\d+,\d+%\b", page_text))
        if num_matches < 4:
            continue

        score = 0
        matched_topics: list[str] = []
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
        PdfPageSlice(
            pagina=p_num,
            score=sc,
            topicos=topics,
            trecho=clean_page_excerpt(txt, max_lines=60),
        )
        for sc, p_num, topics, txt in selected
    ]


def slice_itr_dfp_notes(pages: list[str], max_pages: int = 8) -> list[PdfPageSlice]:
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

    candidates_by_cat: dict[str, list[tuple[int, int, str]]] = {
        cat[0]: [] for cat in note_categories
    }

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

    selected_map: dict[int, PdfPageSlice] = {}
    for cat_name, items in candidates_by_cat.items():
        items.sort(key=lambda x: (-x[0], x[1]))
        for sc, p_num, txt in items[:2]:
            if p_num not in selected_map:
                selected_map[p_num] = PdfPageSlice(
                    pagina=p_num,
                    score=sc,
                    topicos=[cat_name],
                    trecho=clean_page_excerpt(txt, max_lines=55),
                )
            else:
                if cat_name not in selected_map[p_num].topicos:
                    selected_map[p_num].topicos.append(cat_name)

    results = sorted(selected_map.values(), key=lambda x: (-x.score, x.pagina))[:max_pages]
    results.sort(key=lambda x: x.pagina)
    return results


def slice_company_pdfs(
    ticker: str,
    denom_cia: str = "",
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> PdfDossier:
    """Localiza e fatia cirurgicamente todos os PDFs da empresa em `reports/`."""
    found_pdfs = find_company_pdfs(ticker, denom_cia=denom_cia, reports_dir=reports_dir)
    documents_output: list[PdfDocumentSlices] = []

    for doc in found_pdfs:
        pages = extract_pdf_pages(doc["path"])
        total_pages = len(pages)
        if doc["doc_kind"] == "RELEASE":
            slices = slice_release_pages(pages, max_pages=8)
        else:
            slices = slice_itr_dfp_notes(pages, max_pages=6)

        documents_output.append(
            PdfDocumentSlices(
                filename=doc["filename"],
                doc_kind=doc["doc_kind"],
                size_kb=doc["size_kb"],
                total_pages=total_pages,
                sliced_pages_count=len(slices),
                slices=slices,
            )
        )

    return PdfDossier(
        ticker=ticker.strip().upper(),
        reports_dir=str(reports_dir),
        matched_pdfs_count=len(documents_output),
        documents=documents_output,
    )
