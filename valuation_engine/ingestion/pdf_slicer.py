"""Fatiador cirúrgico de páginas de Releases de Resultados e Notas Explicativas ITR/DFP."""

from pathlib import Path
import re

from valuation_engine.ingestion.pdf_extractor import (
    DEFAULT_REPORTS_DIR,
    extract_pdf_pages,
    find_company_pdfs,
    normalize_page_lines,
)
from valuation_engine.routing.router import route_company
from valuation_engine.schemas.common import ModelType
from valuation_engine.schemas.ingestion import PdfDocumentSlices, PdfDossier, PdfPageSlice

_NUMERIC_TOKEN_RE = re.compile(
    r"(?:R\$|US\$)\s*\d+(?:[.,]\d+)*|\b\d{1,3}(?:\.\d{3})+(?:,\d+)?\b|\b\d+,\d+(?:%|x)?\b|\b\d{2,}(?:%|x)?\b",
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
_GLOSSARY_OR_INDEX_RE = re.compile(
    r"(?:^|\n|>\s*)(?:\d+[\.\)]\s*)?gloss[áa]rio\b|[íi]ndice\s+de\s+(?:tabelas|figuras|gr[áa]ficos)"
)
_TOC_HDR_RE = re.compile(
    r"(?:^|\n)\s*(?:\d+[\.\)]\s*)?(?:[íi]ndice(?!\s+de\s+)|"
    r"sum[áa]rio(?!\s+(?:executivo|do\s+desempenho|do\s+resultado|gerencial|financeiro))|"
    r"tabela\s+de\s+conte[úu]do)\b"
)
_TOC_LINE_NUM_RE = re.compile(r"[a-záàâãéêíóôõúç]{3,}.*\s+\d{1,3}\s*$", re.IGNORECASE)

_TopicRule = tuple[str, dict[ModelType | None, int], tuple[re.Pattern[str], ...]]
_NoteRule = tuple[str, tuple[re.Pattern[str], ...], tuple[re.Pattern[str], ...]]
_Candidate = tuple[int, int, list[str], str]


def _w(default: int, *, dcf: int = 0, ddm: int = 0, sotp: int = 0, ans: int = 0) -> dict[ModelType | None, int]:
    return {None: default, "dcf_fcff": dcf, "gordon_ddm": ddm, "sotp_holding": sotp, "saude_ans": ans}


def _topic(name: str, weights: dict[ModelType | None, int], *pats: str) -> _TopicRule:
    return (name, weights, tuple(re.compile(p) for p in pats))


def _note(name: str, primary: tuple[str, ...], secondary: tuple[str, ...]) -> _NoteRule:
    return (name, tuple(re.compile(p) for p in primary), tuple(re.compile(p) for p in secondary))


_RELEASE_TOPICS: tuple[_TopicRule, ...] = (
    _topic("EBITDA / Margem EBITDA / ROIC", _w(5, dcf=6, ddm=1, sotp=2, ans=3),
           r"\bebitda\b", r"margem\s+ebitda", r"\broic\b|retorno\s+sobre\s+o\s+capital\s+investido", r"receita\s+l[íi]quida"),
    _topic("Fluxo de Caixa / FCOL", _w(5, dcf=6, sotp=2, ans=2),
           r"\bfcol\b|fluxo\s+de\s+caixa\s+operacional\s+livre", r"fluxo\s+de\s+caixa\s+livre|gera[çc][ãa]o\s+de\s+caixa|\bfco\b"),
    _topic("CapEx / Investimentos / Guidance", _w(4, dcf=5, ddm=2, sotp=2, ans=2),
           r"\bcapex\b", r"\binvestimentos\b", r"\bguidance\b|proje[çc][õo]es|perspectivas"),
    _topic("Endividamento / Dívida Líquida / Mútuos", _w(5, dcf=6, ddm=1, sotp=5, ans=2),
           r"d[íi]vida\s+l[íi]quida", r"\bendividamento\b|\balavancagem\b", r"cronograma\s+de\s+amortiza|custo\s+da\s+d[íi]vida", r"\bm[úu]tuos?\b"),
    _topic("Derivativos / Hedge / Swap", _w(4, dcf=6, ddm=1, sotp=3, ans=1), r"\bderivativos?\b", r"\bswap\b|\bhedge\b"),
    _topic("Regulatório / RAB / Concessão / Tarifa", _w(4, dcf=5, sotp=1),
           r"base\s+de\s+remunera[çc][ãa]o|\brab\b", r"ativo\s+financeiro\s+(?:setorial|da\s+concess[ãa]o)|passivo\s+regulat[óo]rio",
           r"revis[ãa]o\s+tarif[áa]ria|\btarifa\b|\bconcess[ãa]o\b"),
    _topic("Telecom / Operacional (ARPU / FTTH / 5G)", _w(4, dcf=5),
           r"\barpu\b", r"\bftth\b|fibra\s+[óo]ptica|banda\s+larga", r"\b5g\b"),
    _topic("Rentabilidade Bancária (ROE / ROAE / RSPL)", _w(5, ddm=7, sotp=3, ans=3),
           r"\broe\b|\broae\b|\brspl\b", r"retorno\s+(?:\w+\s+){0,2}sobre\s+o\s+patrim[ôo]nio"),
    _topic("Capital Regulatório (Basileia / CET1)", _w(5, ddm=7, sotp=1),
           r"basileia", r"\bcet1\b|capital\s+principal|common\s+equity\s+tier\s*i"),
    _topic("Qualidade de Crédito (NPL / Inadimplência / Cobertura / PCLD)", _w(5, ddm=7, sotp=1),
           r"\bnpl\b|inadimpl[êe]ncia", r"\bcobertura\b", r"\bpcld\b|\bpdd\b|custo\s+do\s+cr[ée]dito|perda\s+esperada"),
    _topic("Seguros & Saúde (Sinistralidade / Combinado / Prêmios / ANS)", _w(5, ddm=6, sotp=1, ans=7),
           r"sinistralidade|\bmlr\b", r"[íi]ndice\s+combinado|resultado\s+financeiro\s+combinado",
           r"\bpr[êe]mios\b", r"margem\s+de\s+solv[êe]ncia|\bans\b|benefici[áa]rios"),
    _topic("Proventos (Dividendos / JCP / Payout)", _w(4, dcf=2, ddm=6, sotp=6, ans=5),
           r"\bdividendos\b", r"\bjcp\b|juros\s+sobre\s+(?:o\s+)?capital\s+pr[óo]prio", r"\bpayout\b|dividend\s+yield"),
    _topic("Holdings (SOTP / NAV / Desconto / Despesas Adm.)", _w(5, ddm=2, sotp=7, ans=2),
           r"soma\s+das\s+partes|\bsotp\b", r"\bnav\b|valor\s+l[íi]quido\s+dos\s+ativos", r"\bdesconto\b",
           r"valor\s+de\s+mercado\s+das\s+investidas|equival[êe]ncia\s+patrimonial", r"despesas\s+(?:gerais\s+e\s+)?administrativas"),
)

_NOTE_RULES: tuple[_NoteRule, ...] = (
    _note("Nota Explicativa: Provisões e Contingências (Fiscal / Trabalhista / Cível - CPC 25)",
          (r"provis[õo]es\s+(?:para\s+riscos|fiscais,\s*trabalhistas|c[íi]veis,\s*trabalhistas)",
           r"conting[êe]ncias", r"processos judiciais e administrativos", r"perdas prov[áa]veis"),
          (r"trabalhist", r"tribut[áa]ri|fisca", r"c[íi]ve")),
    _note("Nota Explicativa: Empréstimos, Debêntures e Arrendamentos (IFRS 16 / Taxas)",
          (r"empr[ée]stimos,\s*financiamentos e deb[êe]ntures", r"passivos de arrendamento|arrendamento mercantil", r"cronograma de vencimento"),
          (r"cdi", r"ipca", r"vencimento", r"taxa")),
    _note("Nota Explicativa: Benefícios a Empregados / Passivo Atuarial",
          (r"benef[íi]cios a empregados|benef[íi]cios p[óo]s-emprego", r"plano de aposentadoria|assist[êe]ncia m[ée]dica", r"passivo atuarial"),
          (r"atuarial", r"aposentadoria", r"benef[íi]cio definido")),
    _note("Nota Explicativa: Ativos/Passivos Regulatórios e Concessão (RAB / VNR)",
          (r"passivo regulat[óo]rio|passivo financeiro setorial", r"ativo financeiro (?:setorial|da concess[ãa]o)|ativo de contrato",
           r"base de remunera[çc][ãa]o regulat[óo]ria"),
          (r"indeniza", r"concess[ãa]o", r"regulat[óo]rio", r"setorial")),
)


def format_full_page_text(text: str) -> str:
    """Normaliza espaços e quebras de linha da página sem truncar linhas de tabelas."""
    return "\n".join(normalize_page_lines(text, collapse_spaces=True, collapse_blanks=True))


def clean_page_excerpt(text: str, max_lines: int = 55) -> str:
    """Remove linhas em branco excessivas e limita o trecho às linhas mais informativas."""
    cleaned = normalize_page_lines(text, collapse_spaces=False, collapse_blanks=True)
    if len(cleaned) > max_lines:
        return "\n".join(cleaned[:max_lines]) + f"\n... [+{len(cleaned) - max_lines} linhas omitidas nesta página]"
    return "\n".join(cleaned)


def _count_numeric_tokens(text: str) -> int:
    """Conta ocorrências numéricas e monetárias relevantes (R$, %, milhares, anos)."""
    return len(_NUMERIC_TOKEN_RE.findall(text))


def _is_toc_or_glossary_page(text: str) -> bool:
    """Identifica sumários/índices de navegação e páginas de glossário sem descartar Sumário Executivo."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or text.lower().count("....") >= 3:
        return True
    top5 = "\n".join(lines[:5]).lower()
    if _GLOSSARY_OR_INDEX_RE.search(top5):
        return True
    if not _TOC_HDR_RE.search(top5):
        return False
    return sum(1 for ln in lines if "%" not in ln and _TOC_LINE_NUM_RE.search(ln)) >= 4


def _prioritize_portuguese_pages(pages: list[str]) -> list[tuple[int, str]]:
    """Prioriza páginas em português quando o PDF contém blocos bilíngues (PT + EN)."""
    indexed = list(enumerate(pages, start=1))
    if len(pages) < 6:
        return indexed
    counts = [(len(_PT_LANG_RE.findall(t)), len(_EN_LANG_RE.findall(t))) for t in pages]
    if sum(pt >= 3 and pt > en * 2 for pt, en in counts) < 2 or sum(en >= 3 and en > pt * 2 for pt, en in counts) < 2:
        return indexed
    filtered = [pair for pair, (pt, en) in zip(indexed, counts) if not (en >= 3 and en > pt * 2)]
    return filtered if len(filtered) >= 2 else indexed


def _score_release_page(page_text: str, model_type: ModelType | None, num_matches: int) -> tuple[int, list[str]]:
    """Calcula relevância e tópicos cobertos por uma página de release."""
    low = page_text.lower()
    score, topics = 0, []
    for name, weights, patterns in _RELEASE_TOPICS:
        weight = weights.get(model_type, weights[None])
        if weight <= 0:
            continue
        hits = sum(1 for pat in patterns if pat.search(low))
        if hits:
            score += hits * weight
            topics.append(name)
    return (score + min(num_matches // 6, 5), topics) if score else (0, topics)


def _collect_release_candidates(
    prioritized: list[tuple[int, str]],
    model_type: ModelType | None,
    *,
    min_len: int,
    min_nums: int,
    min_score: int,
) -> list[_Candidate]:
    """Filtra e pontua páginas candidatas de um release de resultados."""
    cands: list[_Candidate] = []
    for page_num, page_text in prioritized:
        if len(page_text.strip()) < min_len or _is_toc_or_glossary_page(page_text):
            continue
        num_matches = _count_numeric_tokens(page_text)
        if num_matches < min_nums:
            continue
        score, topics = _score_release_page(page_text, model_type, num_matches)
        if score < min_score:
            continue
        if not topics:
            topics, score = ["Destaques Gerais"], max(1, min(num_matches, 6))
        cands.append((score, page_num, topics, format_full_page_text(page_text)))
    return cands


def _select_slices(
    candidates: list[_Candidate],
    max_pages: int,
    max_chars: int,
    *,
    diversity_bonus: int = 10,
) -> list[PdfPageSlice]:
    """Seleciona páginas por relevância (e diversidade de tópicos opcional) dentro do teto de caracteres."""
    remaining = list(candidates)
    selected: list[_Candidate] = []
    covered: set[str] = set()
    used_chars = 0

    while remaining and len(selected) < max_pages:
        eligible = [(i, item) for i, item in enumerate(remaining) if not selected or used_chars + len(item[3]) <= max_chars]
        if not eligible:
            break
        best_idx, chosen = max(
            eligible,
            key=lambda pair: pair[1][0] + sum(1 for t in pair[1][2] if t not in covered) * diversity_bonus - pair[1][1] * 0.01,
        )
        remaining.pop(best_idx)
        selected.append(chosen)
        covered.update(chosen[2])
        used_chars += len(chosen[3])

    selected.sort(key=lambda item: item[1])
    return [PdfPageSlice(pagina=p_num, score=sc, topicos=topics, trecho=txt) for sc, p_num, topics, txt in selected]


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
    prioritized = _prioritize_portuguese_pages(pages)
    for min_len, min_nums, min_score in ((120, 2, 4), (80, 1, 0)):
        cands = _collect_release_candidates(prioritized, model_type, min_len=min_len, min_nums=min_nums, min_score=min_score)
        if cands:
            return _select_slices(cands, max_pages=max_pages, max_chars=max_chars)
    return []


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
    by_cat: dict[str, list[tuple[int, int, str]]] = {name: [] for name, _, _ in _NOTE_RULES}
    for page_num, page_text in enumerate(pages, start=1):
        # Pular as primeiras 5 páginas que costumam ser Sumário e Demonstrações Brutas
        if page_num <= 5 or len(page_text.strip()) < 200 or _is_toc_or_glossary_page(page_text):
            continue
        num_matches = _count_numeric_tokens(page_text)
        if num_matches < 3:
            continue
        low = page_text.lower()
        for name, primary, secondary in _NOTE_RULES:
            p_hits = sum(1 for pat in primary if pat.search(low))
            s_hits = sum(1 for pat in secondary if pat.search(low)) if p_hits else 0
            if p_hits >= 1 and s_hits >= 1:
                by_cat[name].append((p_hits * 4 + s_hits * 3 + min(num_matches // 6, 5), page_num, format_full_page_text(page_text)))

    merged: dict[int, tuple[int, list[str], str]] = {}
    for cat_name, items in by_cat.items():
        for sc, p_num, txt in sorted(items, key=lambda x: (-x[0], x[1]))[:2]:
            prev_sc, topics, prev_txt = merged.get(p_num, (sc, [], txt))
            if cat_name not in topics:
                topics.append(cat_name)
            merged[p_num] = (max(prev_sc, sc), topics, prev_txt)

    candidates: list[_Candidate] = [(sc, p_num, topics, txt) for p_num, (sc, topics, txt) in merged.items()]
    return _select_slices(candidates, max_pages=max_pages, max_chars=max_chars, diversity_bonus=0)


def slice_company_pdfs(
    ticker: str,
    denom_cia: str = "",
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> PdfDossier:
    """Localiza e fatia cirurgicamente todos os PDFs da empresa em `reports/`."""
    found_pdfs = find_company_pdfs(ticker, denom_cia=denom_cia, reports_dir=reports_dir)
    model_type = route_company(ticker).modelo_recomendado
    pages_list = [extract_pdf_pages(doc["path"]) for doc in found_pdfs]

    total_budget = 29_000
    has_release = any(d["doc_kind"] == "RELEASE" for d in found_pdfs)
    notes_by_idx: dict[int, list[PdfPageSlice]] = {}
    notes_used = 0
    for idx, (doc, pages) in enumerate(zip(found_pdfs, pages_list)):
        if doc["doc_kind"] != "RELEASE":
            budget = 10_000 if has_release else max(8_000, total_budget - notes_used)
            notes_by_idx[idx] = slice_itr_dfp_notes(pages, max_pages=6, max_chars=budget)
            notes_used += sum(len(sl.trecho) for sl in notes_by_idx[idx])

    release_budget = max(18_000, min(28_000, total_budget - notes_used))
    documents: list[PdfDocumentSlices] = []
    for idx, (doc, pages) in enumerate(zip(found_pdfs, pages_list)):
        if doc["doc_kind"] == "RELEASE":
            slices = slice_release_pages(pages, max_pages=8, model_type=model_type, max_chars=release_budget)
            release_budget = max(8_000, release_budget - sum(len(sl.trecho) for sl in slices))
        else:
            slices = notes_by_idx[idx]
        documents.append(
            PdfDocumentSlices(
                filename=doc["filename"], doc_kind=doc["doc_kind"], size_kb=doc["size_kb"],
                total_pages=len(pages), sliced_pages_count=len(slices), slices=slices,
            )
        )

    return PdfDossier(
        ticker=ticker.strip().upper(), reports_dir=str(reports_dir),
        matched_pdfs_count=len(documents), documents=documents,
    )
