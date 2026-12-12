# Plataforma Fundamentalista & Agente Autônomo de Valuation (B3)

Plataforma integrada de avaliação fundamentalista de empresas listadas na B3, combinando uma **Skill Agêntica Customizada**, um **Motor Quantitativo Modular e Tipado em Python (`valuation_engine` + Pydantic v2)** com ingestão oficial da CVM e fatiamento cirúrgico de PDFs, e uma **Aplicação Web Full-Stack (FastAPI + SQLite + Alpine.js)** onde **Python é o Single Source of Truth (SSOT)**.

O projeto segue o paradigma de **Blind Valuation (Modo Cego Anti-Ancoragem)** com validação **Human-in-the-Loop**: o agente coleta dados contábeis oficiais, valida o contrato JSON de entrada e os guardrails junto ao analista humano (`validate`) e executa o motor (`run`) sem jamais visualizar Preço Justo, Preço Teto, *Enterprise Value* ou *NAV* no terminal/chat — revelando o resultado financeiro exclusivamente na interface web.

---

## Arquitetura do Sistema

```mermaid
flowchart TD
    subgraph Ingestao["1. Ingestão Determinística (valuation_engine/ingestion/)"]
        CVM["Portal Dados Abertos CVM<br/>(ZIPs Oficiais DFP & ITR)"]
        PDF["Relatórios Locais (reports/)<br/>(Releases & Notas Explicativas)"]
        Prep["CLI: valuation_cli.py prepare<br/>(cvm_pipeline + pdf_slicer)"]
        CVM --> Prep
        PDF --> Prep
    end

    subgraph Agente["2. CLI Schema-First & Pré-Validação Cega"]
        Route["Roteador Setorial<br/>(valuation_cli.py route)"]
        Schema["Contratos Pydantic v2 & WACC<br/>(valuation_cli.py schema / wacc)"]
        Validate["Pré-Validação Cega (Sem Preços)<br/>(valuation_cli.py validate)"]
        Prep --> Route --> Schema --> Validate
    end

    subgraph Engine["3. Pipelines & Steps SSOT (valuation_engine/)"]
        Steps["Steps Puros<br/>(audit, discount_rate, normalization, guardrails, growth, discounting, bridge, bazin)"]
        DCF["Pipeline A: DCF por FCFF / WACC<br/>(pipelines/dcf.py)"]
        DDM["Pipeline B: Gordon (P/VP) & Clean Surplus DDM<br/>(pipelines/financials.py)"]
        SOTP["Pipeline C: SOTP a Valor Intrínseco<br/>(pipelines/holding.py)"]
        ANS["Pipeline D: DDM Regulatório ANS<br/>(pipelines/saude.py)"]

        Validate --> DCF & DDM & SOTP & ANS
        DCF & DDM & SOTP & ANS --> Steps
    end

    subgraph Export["4. Blind Valuation (io/export + io/dossier_markdown)"]
        Stdout["Terminal / Chat: Dossiê Censurado<br/>(Oculta Preço Justo, Teto e EV/NAV)"]
        JSON["Arquivo: valuations/&lt;TICKER&gt;_valuation.json<br/>(ValuationResult Canônico)"]
        Steps --> Stdout
        Steps --> JSON
    end

    subgraph WebApp["5. Web App & Backend FastAPI (SSOT em Tempo Real)"]
        Front["Interface Fina Alpine.js<br/>(Sem matemática duplicada no browser)"]
        API["Backend FastAPI<br/>(/api/calculate, /api/calculate/wacc, /api/route/{ticker}, /valuations, /api/quote)"]
        DB[("SQLite (WAL Mode)<br/>payload_json + Colunas Resumo")]
        Brapi["Brapi API<br/>(Cotações B3 em Tempo Real)"]

        JSON -->|"Importação ValuationResult"| Front
        Front <-->|"REST JSON (POST /api/calculate)"| API
        API <--> DB
        API <-->|"httpx AsyncClient"| Brapi
    end
```

---

## Principais Diferenciais Técnicos

### 1. Pipeline Determinístico de Ingestão (`valuation_engine/ingestion/` & `registry/`)
Para eliminar alucinações numéricas de LLMs e evitar a leitura bruta de PDFs extensos na janela de contexto:
* **Registro Unificado (`registry/companies.py`):** Mapeia tickers da B3, códigos CVM (`cd_cvm`), aliases de PDFs e os 8 perfis de risco setorial (`SECTOR_RISK_PROFILES`) com $\beta$ e *spread* estatal.
* **Extração Oficial CVM (`cvm_client.py`, `cvm_reader.py`, `cvm_parsers.py`, `cvm_pipeline.py`):** Faz download e cache local (`data/cvm_cache/`) dos ZIPs de **DFP** (3 exercícios fechados de DRE e DFC) e **ITR** ($t=0$), priorizando balanços consolidados (`con`) com fallback automático para individuais (`ind`).
* **Tratamento Contábil Automatizado:** Converte escalas (`MIL` vs. `UNIDADE`) para R$ Milhões, corrige composição do capital social ex-tesouraria, segrega **Dívida Financeira ex-IFRS 16** de **Passivos de Arrendamento (IFRS 16)** e extrai **Provisões CPC 25**, **Passivos Atuariais** e **Ativos/Passivos Regulatórios**.
* **Slicer Cirúrgico de PDFs (`pdf_extractor.py`, `pdf_slicer.py`):** Filtra sumários e páginas de baixa densidade numérica via `pdftotext -layout`, pontuando por regex temático para extrair apenas as páginas críticas de *Releases* e Notas Explicativas.

### 2. Contratos Pydantic v2, Steps Puros & Quatro Pipelines (`valuation_engine/`)
Implementados sobre contratos estritos **Pydantic v2** (`schemas/`) e funções puras (`steps/`) sem dependências numéricas pesadas como Pandas ou NumPy:
* **DCF por FCFF / WACC (`pipelines/dcf.py`):** Suporta projeção por taxas explícitas, composição CPC 03 (`FCFFComponents`) ou vetor em **Curva "J"** (`fluxos_explicitos`), **Valor Terminal por Anuidade Crescente Finita + Indenização de RAB** corrigida por IPCA para concessões, normalização de déficit de CapEx, escudo fiscal dos juros no FCO e dedução ortogonal de quase-dívidas com benefício fiscal de IRPJ/CSLL gerando cenários Base e Ajustado.
* **Gordon Growth & Clean Surplus DDM (`pipelines/financials.py`):** Avalia Bancos e Seguradoras via $P/VP_{\text{Justo}} = (\text{ROE} - g) / (K_e - g)$ e DDM multiestágio com contabilidade **Clean Surplus** ($VPA_t = VPA_{t-1} + LPA_t - DPA_t$), teto cíclico de ROE (`roe_10a`), verificação dinâmica de *spread* $(K_e - g)$ e ajuste gradual/estrito de margem de segurança (PDD, sinistralidade, *bancassurance*).
* **SOTP a Valor Intrínseco (`pipelines/holding.py`):** Avalia Holdings (ex.: `ITSA4`) bloqueando cotações de mercado como fallback para investidas (`BlindValuationRef` lê `preco_justo` de um `ValuationResult` JSON ou exige `preco_justo_intrinseco > 0`), harmoniza o Valor Presente das despesas administrativas (G&A) com o desconto estrutural de holding e deduz vazamento de PIS/COFINS (9,25%) sobre JCP recebido.
* **DDM Regulatório ANS (`pipelines/saude.py`):** Modela Operadoras de Planos de Saúde (RN 569/2022) calibrando Sinistralidade Médica (MLR), retenção compulsória de capital ($\Delta \text{Receita} \times k_{\text{ANS}}$) e capitalização da retenção voluntária no *float* financeiro.
* **Módulo Transversal de Décio Bazin (`steps/bazin.py`):** Calcula Preços Tetos de 6% e 8% e *Yield-on-Cost* no Preço Teto do modelo sobre proventos líquidos de IRRF (15% sobre a fração em JCP).

### 3. Guardrails Anti-Alucinação e Modo Cego (*Blind Valuation*)
* **Auditoria de Recência (`steps/audit.py`):** Exige `AuditMetadata` (`ano_base`, `trimestre_itr`, `fonte_evidencia`), abortando execuções com balanço defasado (`ano_atual - ano_base > 1`).
* **Consistência Nominal (Equação de Fisher em `steps/discount_rate.py`):** Calcula $R_{f,\text{nominal}} = (1 + \text{NTN-B})(1 + \text{IPCA}) - 1$, impõe pisos dinâmicos para WACC e $K_e$ e aplica tetos para $g_{\text{perp}}$ (`steps/guardrails.py`).
* **Triângulo de Crescimento (`steps/growth.py`):** Verifica CAGR histórico, desvio do ano-base e decomposição de $g_1$ ($\text{IPCA} + \Delta\text{Volume} + \Delta\text{Share/Pricing}$) dentro de `0,05 p.p.`.
* **Blindagem no Terminal (`io/dossier_markdown.py`, `pipelines/*/validate_*`):** O subcomando `validate` emite apenas auditoria, normalização, guardrails e crescimento (zero preços/EV/Equity/NAV), e `format_blind_dossier()` censura todos os valores financeiros finais no terminal após gravar o JSON canônico `ValuationResult`.

### 4. Backend FastAPI SSOT & Interface Fina Alpine.js
* **Endpoints SSOT (`routers/calculate.py`):**
  * `POST /api/calculate` — executa `run_valuation(req)` e retorna `ValuationResult` canônico.
  * `POST /api/calculate/wacc` — calcula `WACCResult` determinístico via `calculate_wacc`.
  * `GET /api/route/{ticker}` — retorna `RouteDecision` do roteador setorial.
* **Autenticação & Cotações (`routers/auth.py`, `security.py`, `routers/quotes.py`):** Login com **Bcrypt** + JWT (`HS256`) em cookie `HttpOnly` e proxy assíncrono `GET /api/quote/{ticker}` via `httpx.AsyncClient` para a API da Brapi.
* **Persistência Canônica (`models.py`, `database.py`, `routers/valuations.py`):** Tabela `valuations` armazena o documento canônico `ValuationResult` em `payload_json` junto às colunas resumo (`ticker`, `modelo`, `preco_atual`, `preco_justo`, `preco_teto`, `margem_seguranca`), em SQLite (`PRAGMA journal_mode=WAL`).
* **Frontend Fino (`frontend/static/calculator.js`):** Zero matemática financeira duplicada em JavaScript; todas as edições e simulações disparam `POST /api/calculate` (com *debounce* e `AbortController`), e tanto a importação de JSON quanto o carregamento do histórico hidratam o formulário diretamente a partir de `ValuationResult.inputs` e `ValuationResult`.

---

## Estrutura do Repositório

```text
├── .agents/skills/dcf-valuation/
│   └── SKILL.md                      # Instruções e regras da skill agêntica (4 Fases + Modo Cego)
├── valuation_engine/                 # Motor quantitativo modular SSOT (Pydantic v2)
│   ├── __init__.py                   # Exportações públicas canônicas
│   ├── registry/
│   │   ├── __init__.py
│   │   └── companies.py              # Registro de tickers/CVM, aliases de PDF e perfis de risco setorial
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── common.py                 # AuditMetadata, GuardrailReport, WACC, Bazin, cenários, projeções
│   │   ├── ingestion.py              # CapitalStructure, BalanceSheetSnapshot, PeriodFinancials, PreparedDossier
│   │   ├── inputs.py                 # DCFInput, FinancialsInput, HoldingInput, SaudeInput, ValuationRequest
│   │   └── outputs.py                # ValuationResult, ValidationOnlyResult e detalhes por modelo
│   ├── steps/
│   │   ├── __init__.py
│   │   ├── audit.py                  # Auditoria obrigatória de recência contábil
│   │   ├── bazin.py                  # Preços Tetos de Décio Bazin (6% e 8%, líquido de IRRF s/ JCP)
│   │   ├── bridge.py                 # Quase-dívidas, bridge EV→Equity, SOTP NAV e margem de segurança
│   │   ├── discount_rate.py          # Fisher nominal, Ke CAPM e WACC
│   │   ├── discounting.py            # Projeções, valor terminal finito/perpétuo, Gordon e DDMs
│   │   ├── growth.py                 # CAGR, convergência e validação vetorial de g1
│   │   ├── guardrails.py             # Pisos de WACC/Ke, tetos de g_perp, ROE/PDD/MLR e validações
│   │   └── normalization.py          # FCFF CPC 03 e normalização de déficit de CapEx
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── cvm_client.py             # Download e cache de ZIPs oficiais CVM (DFP/ITR)
│   │   ├── cvm_reader.py             # Resolução de empresas e leitura de linhas CSV nos ZIPs
│   │   ├── cvm_parsers.py            # Parsers puros de Capital Social, Balanço, DRE e DFC
│   │   ├── cvm_pipeline.py           # Consolidação de CvmAccountingDossier
│   │   ├── pdf_extractor.py          # Descoberta de PDFs em reports/ e extração via pdftotext
│   │   ├── pdf_slicer.py             # Pontuação e fatiamento cirúrgico de páginas relevantes
│   │   └── prepare.py                # Orquestração de PreparedDossier (CVM + PDFs)
│   ├── pipelines/
│   │   ├── __init__.py
│   │   ├── dcf.py                    # validate_dcf / run_dcf
│   │   ├── financials.py             # validate_financials / run_financials
│   │   ├── holding.py                # validate_holding / run_holding
│   │   ├── saude.py                  # validate_saude / run_saude
│   │   └── runner.py                 # Dispatch unificado (run_valuation / validate_valuation_request)
│   ├── routing/
│   │   ├── __init__.py
│   │   └── router.py                 # Roteador metodológico por ticker/setor (RouteDecision)
│   └── io/
│       ├── __init__.py
│       ├── export.py                 # Serialização e leitura canônica de ValuationResult JSON
│       └── dossier_markdown.py       # Dossiê em Modo Cego, relatório de validação e Markdown CVM/PDF
├── routers/                          # Rotas da aplicação FastAPI
│   ├── auth.py                       # POST /login e POST /logout (Bcrypt + JWT HttpOnly)
│   ├── calculate.py                  # POST /api/calculate, POST /api/calculate/wacc, GET /api/route/{ticker}
│   ├── valuations.py                 # GET, POST e DELETE /valuations (isolados por usuário)
│   ├── quotes.py                     # GET /api/quote/{ticker} (Proxy assíncrono para Brapi API)
│   └── pages.py                      # GET / (Renderização SSR Jinja2 condicional ao cookie JWT)
├── frontend/                         # Interface Web fina
│   ├── static/
│   │   ├── calculator.js             # Estado Alpine.js hidratado pelo SSOT (/api/calculate)
│   │   └── style.css                 # Estilização da interface
│   └── templates/                    # Templates Jinja2 (login.html, calculator.html e parciais)
├── tests/                            # Suíte de testes em camadas (pytest)
│   ├── registry/                     # Testes de registro setorial e roteamento
│   ├── ingestion/                    # Testes de parsers CVM, pipeline e fatiador de PDF
│   ├── steps/                        # Testes unitários dos steps puros
│   ├── pipelines/                    # Testes integrados dos 4 pipelines
│   ├── io/                           # Testes de exportação JSON e invariantes de Modo Cego
│   ├── cli/                          # Testes dos 6 subcomandos schema-first da CLI
│   └── api/                          # Testes FastAPI TestClient, CRUD SQLite e contrato frontend
├── valuation_cli.py                  # CLI schema-first (prepare, route, schema, wacc, validate, run)
├── create_user.py                    # CLI administrativo para gestão de usuários no SQLite
├── main.py                           # Ponto de entrada FastAPI, middlewares e montagem de rotas
├── database.py                       # Configuração SQLAlchemy e SQLite WAL
├── models.py                         # Modelos ORM (UserDB e ValuationDB com payload_json)
├── schemas.py                        # Contratos FastAPI (LoginRequest, ValuationSaveRequest, ValuationRecordResponse)
├── security.py                       # Validação de cookie e decodificação JWT
├── PROMPT_TEMPLATE.md                # Template de prompt para execução da skill agêntica
├── pyproject.toml                    # Dependências de produção e grupo dev (pytest)
├── Dockerfile                        # Build enxuto com Python 3.11-slim e uv
├── docker-compose.yml                # Orquestração de containers (API + Caddy)
└── Caddyfile                         # Reverse proxy, HTTPS automático e /static
```

---

## Como Executar

### Pré-requisitos
* **Python 3.11+** e gerenciador de pacotes **[uv](https://docs.astral.sh/uv/)** (ou ambiente `.venv`)
* `poppler-utils` (`pdftotext`) instalado no sistema (opcional, utilizado para fatiamento de PDFs locais em `reports/`)

### 1. Instalação Local
```bash
# Instalar dependências (incluindo grupo dev com pytest)
uv sync

# Configurar variáveis de ambiente
cp .env.example .env  # ou crie um arquivo .env com SECRET_KEY e BRAPI_TOKEN
```

### 2. Gerenciar Usuários e Iniciar a Aplicação Web
```bash
# Criar um usuário para acesso à plataforma web
uv run python create_user.py --username admin --name "Administrador"

# Iniciar o servidor FastAPI em modo de desenvolvimento
uv run uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Fluxo Schema-First na CLI (`valuation_cli.py`)
```bash
# 1. Identificar a metodologia recomendada para um ativo
.venv/bin/python valuation_cli.py route --ticker SAPR4

# 2. Extrair dados contábeis oficiais da CVM (DFP/ITR) e fatiar PDFs de reports/
.venv/bin/python valuation_cli.py prepare --ticker SAPR4

# 3. Consultar o JSON Schema vivo do contrato de entrada e calcular o WACC
.venv/bin/python valuation_cli.py schema dcf_fcff
.venv/bin/python valuation_cli.py wacc \
  --ntnb 6.5 --ipca 3.5 --beta 0.5 --erp 5.5 \
  --spread-estatal 1.0 --kd-bruto 12.0 --aliquota-ir 34.0 --equity-ratio 50.0

# 4. Pré-validar premissas em Modo Cego (recência, guardrails e crescimento; zero preços)
.venv/bin/python valuation_cli.py validate --stdin < spec.json

# 5. Executar o pipeline SSOT, salvar ValuationResult JSON e imprimir dossiê cego
.venv/bin/python valuation_cli.py run --stdin --out valuations/SAPR4_valuation.json < spec.json
```
*(Em ambientes com `uv` configurado, os comandos acima também podem ser executados com `uv run python valuation_cli.py ...`.)*

### 4. Executar a Suíte de Testes Automatizados (`pytest`)
```bash
# Suíte completa em todas as camadas (registry, ingestion, steps, pipelines, io, cli, api)
.venv/bin/python -m pytest -v

# Ou via uv
uv run pytest -v

# Subconjunto rápido de domínio puro, ingestão e registro
.venv/bin/python -m pytest tests/steps tests/ingestion tests/registry -v
```

### 5. Deploy em Produção (Docker Compose + Caddy)
```bash
docker compose up -d --build
```
