"""Fatiador cirúrgico de páginas de Releases de Resultados e Notas Explicativas ITR/DFP."""

import re
from pathlib import Path

from valuation_engine.ingestion.pdf_extractor import (
    DEFAULT_REPORTS_DIR,
    extract_pdf_pages,
    find_company_pdfs,
)
from valuation_engine.routing.router import route_company
from valuation_engine.schemas.common import ModelType
from valuation_engine.schemas.ingestion import (
    PdfDocumentSlices,
    PdfDossier,
    PdfPageSlice,
)

_MULTI_SPACE_RE = re.compile(r" {3,}")

_NUMERIC_TOKEN_RE = re.compile(
    r"(?:R\$|US\$)\s*\d+(?:[.,]\d+)*"
    r"|\b\d{1,3}(?:\.\d{3})+(?:,\d+)?\b"
    r"|\b\d+,\d+(?:%|x)?\b"
    r"|\b\d{2,}(?:%|x)?\b",
    re.IGNORECASE,
)

_PT_LANG_RE = re.compile(
    r"\b(?:receita|lucro|resultado|trimestre|patrim[ôo]nio|d[íi]vida|despesas|"
    r"ativos|varia[çc][ãa]o|ebitda|investimentos|acionistas|participa[çc][õo]es)\b",
    re.IGNORECASE,
)
_EN_LANG_RE = re.compile(
    r"\b(?:revenue|net\s+income|earnings|quarter|equity|debt|expenses|"
    r"assets|change|highlights|shareholders|operating)\b",
    re.IGNORECASE,
)

# (topic_name, patterns, weights_by_model_type)
_RELEASE_TOPIC_RULES: list[tuple[str, list[str], dict[ModelType | None, int]]] = [
    (
        "EBITDA / Margem EBITDA / ROIC",
        [
            r"\bebitda(?:[\s\-]*(?:al|ajustado|normalizado|recorrente|reportado))?\b",
            r"margem\s+ebitda",
            r"\broic\b|retorno\s+sobre\s+o\s+capital\s+investido",
            r"receita\s+l[íi]quida",
        ],
        {"dcf_fcff": 6, "gordon_ddm": 1, "sotp_holding": 2, "saude_ans": 3, None: 5},
    ),
    (
        "Fluxo de Caixa / FCOL",
        [
            r"\bfcol\b|fluxo\s+de\s+caixa\s+operacional\s+livre",
            r"fluxo\s+de\s+caixa\s+livre|gera[çc][ãa]o\s+de\s+caixa|\bfco\b",
        ],
        {"dcf_fcff": 6, "gordon_ddm": 0, "sotp_holding": 2, "saude_ans": 2, None: 5},
    ),
    (
        "CapEx / Investimentos / Guidance",
        [
            r"\bcapex\b",
            r"\binvestimentos\b",
            r"\bguidance\b|proje[çc][õo]es|perspectivas",
        ],
        {"dcf_fcff": 5, "gordon_ddm": 2, "sotp_holding": 2, "saude_ans": 2, None: 4},
    ),
    (
        "Endividamento / Dívida Líquida / Mútuos",
        [
            r"d[íi]vida\s+l[íi]quida",
            r"\bendividamento\b|\balavancagem\b",
            r"cronograma\s+de\s+amortiza|custo\s+da\s+d[íi]vida",
            r"\bsgel\b|\bm[úu]tuos?\b",
        ],
        {"dcf_fcff": 6, "gordon_ddm": 1, "sotp_holding": 5, "saude_ans": 2, None: 5},
    ),
    (
        "Derivativos / Hedge / Swap",
        [
            r"\bderivativos?\b",
            r"\bswap\b|\bhedge\b",
        ],
        {"dcf_fcff": 6, "gordon_ddm": 1, "sotp_holding": 3, "saude_ans": 1, None: 4},
    ),
    (
        "Regulatório / RAB / Concessão / Tarifa",
        [
            r"base\s+de\s+remunera[çc][ãa]o|\brab\b",
            r"ativo\s+financeiro\s+(?:setorial|da\s+concess[ãa]o)|passivo\s+regulat[óo]rio",
            r"revis[ãa]o\s+tarif[áa]ria|\btarifa\b|\bconcess[ãa]o\b|\bagepar\b|\baneel\b|\barsesp\b",
        ],
        {"dcf_fcff": 5, "gordon_ddm": 0, "sotp_holding": 1, "saude_ans": 0, None: 4},
    ),
    (
        "Telecom / Operacional (ARPU / FTTH / 5G / Fistel)",
        [
            r"\barpu\b",
            r"\bftth\b|ultrafibra|fibra\s+[óo]ptica|banda\s+larga",
            r"\b5g\b",
            r"\bfistel\b|\btff\b",
        ],
        {"dcf_fcff": 5, "gordon_ddm": 0, "sotp_holding": 0, "saude_ans": 0, None: 4},
    ),
    (
        "Rentabilidade Bancária (ROE / ROAE / RSPL)",
        [
            r"\broe\b|\broae\b|\brspl\b",
            r"retorno\s+(?:recorrente\s+)?(?:gerencial\s+)?sobre\s+o\s+patrim[ôo]nio",
        ],
        {"dcf_fcff": 0, "gordon_ddm": 7, "sotp_holding": 3, "saude_ans": 3, None: 5},
    ),
    (
        "Capital Regulatório (Basileia / CET1)",
        [
            r"basileia",
            r"\bcet1\b|capital\s+principal|common\s+equity\s+tier\s*i",
        ],
        {"dcf_fcff": 0, "gordon_ddm": 7, "sotp_holding": 1, "saude_ans": 0, None: 5},
    ),
    (
        "Qualidade de Crédito (NPL / Inadimplência / Cobertura / PCLD)",
        [
            r"\bnpl\b|inadimpl[êe]ncia",
            r"[íi]ndice\s+de\s+cobertura|\bcobertura\b",
            r"\bpcld\b|\bpdd\b|custo\s+do\s+cr[ée]dito|perda\s+esperada",
        ],
        {"dcf_fcff": 0, "gordon_ddm": 7, "sotp_holding": 1, "saude_ans": 0, None: 5},
    ),
    (
        "Seguros & Saúde (Sinistralidade / Combinado / Prêmios / ANS)",
        [
            r"sinistralidade|\bmlr\b",
            r"[íi]ndice\s+combinado|resultado\s+financeiro\s+combinado",
            r"pr[êe]mios\s+(?:emitidos|ganhos)|pr[êe]mios",
            r"margem\s+de\s+solv[êe]ncia|\bans\b|benefici[áa]rios",
        ],
        {"dcf_fcff": 0, "gordon_ddm": 6, "sotp_holding": 1, "saude_ans": 7, None: 5},
    ),
    (
        "Proventos (Dividendos / JCP / Payout)",
        [
            r"\bdividendos\b",
            r"\bjcp\b|juros\s+sobre\s+(?:o\s+)?capital\s+pr[óo]prio",
            r"\bpayout\b|dividend\s+yield",
        ],
        {"dcf_fcff": 2, "gordon_ddm": 6, "sotp_holding": 6, "saude_ans": 5, None: 4},
    ),
    (
        "Holdings (SOTP / NAV / Desconto / Despesas Adm.)",
        [
            r"soma\s+das\s+partes|\bsotp\b",
            r"\bnav\b|valor\s+l[íi]quido\s+dos\s+ativos",
            r"desconto\s+de\s+holding|\bdesconto\b",
            r"valor\s+de\s+mercado\s+das\s+investidas|equival[êe]ncia\s+patrimonial",
            r"despesas\s+(?:gerais\s+e\s+)?administrativas",
        ],
        {"dcf_fcff": 0, "gordon_ddm": 2, "sotp_holding": 7, "saude_ans": 2, None: 5},
    ),
]


def format_full_page_text(text: str) -> str:
    """Normaliza espaços e quebras de linha da página sem truncar linhas de tabelas."""
    cleaned: list[str] = []
    blank_streak = 0
    for ln in text.splitlines():
        normalized = _MULTI_SPACE_RE.sub("  ", ln.rstrip())
        if not normalized.strip():
            blank_streak += 1
            if blank_streak <= 1 and cleaned:
                cleaned.append("")
        else:
            blank_streak = 0
            cleaned.append(normalized)
    while cleaned and not cleaned[-1]:
        cleaned.pop()
    return "\n".join(cleaned)


def _count_numeric_tokens(text: str) -> int:
    """Conta ocorrências numéricas e monetárias relevantes (R$, %, milhares, anos)."""
    return len(_NUMERIC_TOKEN_RE.findall(text))


def _is_toc_or_glossary_page(text: str) -> bool:
    """Identifica sumários/índices de navegação e páginas de glossário sem descartar Sumário Executivo."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return True

    low = text.lower()
    if low.count("....") >= 4:
        return True
    if sum(1 for ln in lines if re.search(r"\.{4,}\s*\d+\s*$", ln)) >= 3:
        return True

    top5 = "\n".join(lines[:5]).lower()
    if re.search(r"(?:^|\n)\s*(?:\d+[\.\)]\s*)?gloss[áa]rio\b|>\s*gloss[áa]rio\b", top5):
        return True

    if re.search(r"[íi]ndice\s+de\s+(?:tabelas|figuras|gr[áa]ficos)", top5):
        return True

    has_toc_header = bool(
        re.search(
            r"(?:^|\n)\s*(?:\d+[\.\)]\s*)?(?:[íi]ndice|"
            r"sum[áa]rio(?!\s+(?:executivo|do\s+desempenho|do\s+resultado|gerencial|financeiro))|"
            r"tabela\s+de\s+conte[úu]do)\b",
            top5,
        )
    )
    has_indice_word = bool(re.search(r"\b[íi]ndice\b", top5)) and not re.search(
        r"[íi]ndice\s+de\s+(?:cobertura|inadimpl|efici|basileia|capital|combinado|"
        r"sinistralidade|liquidez|desempenho|comissionamento)",
        top5,
    )
    toc_numbered_lines = sum(
        1
        for ln in lines
        if re.search(r"[a-záàâãéêíóôõúç]{3,}.*\s+\d{1,3}\s*$", ln, re.IGNORECASE)
        and "%" not in ln
    )
    return (has_toc_header or has_indice_word) and toc_numbered_lines >= 4


def _prioritize_portuguese_pages(pages: list[str]) -> list[tuple[int, str]]:
    """Prioriza páginas em português quando o PDF é bilíngue (PT + EN)."""
    indexed = [(idx + 1, txt) for idx, txt in enumerate(pages)]
    if len(pages) < 6:
        return indexed

    mid = len(pages) // 2
    pt_counts = [len(_PT_LANG_RE.findall(txt)) for txt in pages]
    en_counts = [len(_EN_LANG_RE.findall(txt)) for txt in pages]

    pt_first, en_first = sum(pt_counts[:mid]), sum(en_counts[:mid])
    pt_second, en_second = sum(pt_counts[mid:]), sum(en_counts[mid:])

    pt_then_en = pt_first > en_first * 2 and pt_first >= 8 and en_second > pt_second * 2 and en_second >= 8
    en_then_pt = en_first > pt_first * 2 and en_first >= 8 and pt_second > en_second * 2 and pt_second >= 8
    if not (pt_then_en or en_then_pt):
        return indexed

    filtered = [
        (pnum, txt)
        for (pnum, txt), pt_c, en_c in zip(indexed, pt_counts, en_counts)
        if not (en_c > pt_c * 2 and en_c >= 3)
    ]
    return filtered if len(filtered) >= 2 else indexed


def _select_diverse_slices(
    candidates: list[tuple[int, int, list[str], str]],
    max_pages: int,
    max_chars: int,
) -> list[PdfPageSlice]:
    """Seleciona páginas maximizando relevância e diversidade de tópicos dentro do teto de caracteres."""
    remaining = list(candidates)
    selected: list[tuple[int, int, list[str], str]] = []
    covered_topics: set[str] = set()
    used_chars = 0

    while remaining and len(selected) < max_pages:
        best_idx: int | None = None
        best_eff = float("-inf")
        for idx, (score, page_num, topics, formatted_txt) in enumerate(remaining):
            if selected and used_chars + len(formatted_txt) > max_chars:
                continue
            new_topics = sum(1 for t in topics if t not in covered_topics)
            eff = score + new_topics * 10 - page_num * 0.01
            if eff > best_eff:
                best_eff = eff
                best_idx = idx

        if best_idx is None:
            break

        chosen = remaining.pop(best_idx)
        selected.append(chosen)
        covered_topics.update(chosen[2])
        used_chars += len(chosen[3])

    selected.sort(key=lambda item: item[1])
    return [
        PdfPageSlice(
            pagina=p_num,
            score=sc,
            topicos=topics,
            trecho=txt,
        )
        for sc, p_num, topics, txt in selected
    ]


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


def slice_release_pages(
    pages: list[str],
    max_pages: int = 8,
    model_type: ModelType | None = None,
    max_chars: int = 28000,
) -> list[PdfPageSlice]:
    """Seleciona cirurgicamente as páginas do Release de Resultados conforme o `model_type`,
    evitando sumários/glossários, priorizando a versão em português e mantendo diversidade de tópicos
    sem truncar tabelas no meio da página.
    """
    if not pages or max_pages <= 0:
        return []

    prioritized_pages = _prioritize_portuguese_pages(pages)

    def _collect_candidates(min_len: int, min_nums: int, min_score: int) -> list[tuple[int, int, list[str], str]]:
        cands: list[tuple[int, int, list[str], str]] = []
        for page_num, page_text in prioritized_pages:
            if len(page_text.strip()) < min_len or _is_toc_or_glossary_page(page_text):
                continue
            num_matches = _count_numeric_tokens(page_text)
            if num_matches < min_nums:
                continue

            low = page_text.lower()
            score = 0
            matched_topics: list[str] = []
            for topic_name, patterns, weights_map in _RELEASE_TOPIC_RULES:
                weight = weights_map.get(model_type, weights_map[None])
                if weight <= 0:
                    continue
                hits = sum(1 for pat in patterns if re.search(pat, low))
                if hits > 0:
                    score += hits * weight
                    matched_topics.append(topic_name)

            if score >= min_score:
                score += min(num_matches // 6, 5)
                cands.append((score, page_num, matched_topics, format_full_page_text(page_text)))
        return cands

    scored_pages = _collect_candidates(min_len=120, min_nums=2, min_score=4)
    if not scored_pages:
        scored_pages = _collect_candidates(min_len=80, min_nums=1, min_score=1)
    if not scored_pages:
        fallback_cands: list[tuple[int, int, list[str], str]] = []
        for page_num, page_text in prioritized_pages:
            if len(page_text.strip()) < 80 or _is_toc_or_glossary_page(page_text):
                continue
            nums = _count_numeric_tokens(page_text)
            if nums >= 1:
                fallback_cands.append(
                    (max(1, min(nums, 6)), page_num, ["Destaques Gerais"], format_full_page_text(page_text))
                )
        scored_pages = fallback_cands

    return _select_diverse_slices(scored_pages, max_pages=max_pages, max_chars=max_chars)


def slice_itr_dfp_notes(
    pages: list[str],
    max_pages: int = 8,
    max_chars: int = 24000,
) -> list[PdfPageSlice]:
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
        if _is_toc_or_glossary_page(page_text) or len(low.strip()) < 200:
            continue

        num_matches = _count_numeric_tokens(page_text)
        if num_matches < 3:
            continue

        for cat_name, primary_pats, secondary_pats in note_categories:
            p_hits = sum(1 for pat in primary_pats if re.search(pat, low))
            if p_hits == 0:
                continue
            s_hits = sum(1 for pat in secondary_pats if re.search(pat, low))
            if p_hits >= 1 and s_hits >= 1:
                score = p_hits * 4 + s_hits * 3 + min(num_matches // 6, 5)
                candidates_by_cat[cat_name].append((score, page_num, format_full_page_text(page_text)))

    selected_map: dict[int, PdfPageSlice] = {}
    for cat_name, items in candidates_by_cat.items():
        items.sort(key=lambda x: (-x[0], x[1]))
        for sc, p_num, txt in items[:2]:
            if p_num not in selected_map:
                selected_map[p_num] = PdfPageSlice(
                    pagina=p_num,
                    score=sc,
                    topicos=[cat_name],
                    trecho=txt,
                )
            else:
                if cat_name not in selected_map[p_num].topicos:
                    selected_map[p_num].topicos.append(cat_name)

    ranked = sorted(selected_map.values(), key=lambda x: (-x.score, x.pagina))[:max_pages]
    budgeted: list[PdfPageSlice] = []
    used_chars = 0
    for sl in ranked:
        if budgeted and used_chars + len(sl.trecho) > max_chars:
            continue
        budgeted.append(sl)
        used_chars += len(sl.trecho)

    budgeted.sort(key=lambda x: x.pagina)
    return budgeted


def slice_company_pdfs(
    ticker: str,
    denom_cia: str = "",
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> PdfDossier:
    """Localiza e fatia cirurgicamente todos os PDFs da empresa em `reports/`."""
    found_pdfs = find_company_pdfs(ticker, denom_cia=denom_cia, reports_dir=reports_dir)
    model_type = route_company(ticker).modelo_recomendado
    extracted_pages = [extract_pdf_pages(doc["path"]) for doc in found_pdfs]

    total_budget = 29_000
    has_release = any(doc["doc_kind"] == "RELEASE" for doc in found_pdfs)
    notes_slices_by_idx: dict[int, list[PdfPageSlice]] = {}
    notes_used_chars = 0

    for idx, (doc, pages) in enumerate(zip(found_pdfs, extracted_pages)):
        if doc["doc_kind"] == "RELEASE":
            continue
        per_note_budget = 10_000 if has_release else max(8_000, total_budget - notes_used_chars)
        slices = slice_itr_dfp_notes(pages, max_pages=6, max_chars=per_note_budget)
        notes_slices_by_idx[idx] = slices
        notes_used_chars += sum(len(sl.trecho) for sl in slices)

    release_budget = max(18_000, min(28_000, total_budget - notes_used_chars))

    documents_output: list[PdfDocumentSlices] = []
    for idx, (doc, pages) in enumerate(zip(found_pdfs, extracted_pages)):
        if doc["doc_kind"] == "RELEASE":
            slices = slice_release_pages(
                pages,
                max_pages=8,
                model_type=model_type,
                max_chars=release_budget,
            )
            release_budget = max(8_000, release_budget - sum(len(sl.trecho) for sl in slices))
        else:
            slices = notes_slices_by_idx.get(idx, [])

        documents_output.append(
            PdfDocumentSlices(
                filename=doc["filename"],
                doc_kind=doc["doc_kind"],
                size_kb=doc["size_kb"],
                total_pages=len(pages),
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
