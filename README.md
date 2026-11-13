# Plataforma Fundamentalista & Agente Autônomo de Valuation (B3)

Plataforma integrada de avaliação fundamentalista de empresas listadas na B3, combinando uma **Skill Agêntica Customizada (Antigravity CLI)**, um **Motor Quantitativo Determinístico em Python (`valuation_engine`)** com ingestão direta da CVM e fatiamento cirúrgico de PDFs, e uma **Aplicação Web Full-Stack (FastAPI + SQLite + Alpine.js)** hospedada em VPS na Oracle Cloud via Docker e Caddy.

O projeto foi desenhado sob o paradigma de **Blind Valuation (Modo Cego Anti-Ancoragem)** com validação **Human-in-the-Loop**: o agente coleta dados contábeis oficiais, estrutura e valida as premissas econômicas junto ao analista humano e executa os modelos matemáticos sem jamais ter acesso ao Preço Justo, Preço Teto ou *Enterprise Value* no terminal/chat, revelando o preço-alvo exclusivamente na interface web.

---

## Arquitetura do Sistema

```mermaid
flowchart TD
    subgraph Ingestao["1. Engenharia de Contexto & Coleta Determinística"]
        CVM["Portal Dados Abertos CVM<br/>(ZIPs Oficiais DFP & ITR)"]
        PDF["Relatórios Locais (reports/)<br/>(Releases & Notas Explicativas)"]
        Prep["CLI: valuation_cli.py prepare<br/>(cvm_fetcher.py + pdf_slicer.py)"]
        CVM --> Prep
        PDF --> Prep
    end

    subgraph Agente["2. Skill Agêntica & Validação Human-in-the-Loop"]
        Route["Roteador Setorial<br/>(valuation_cli.py route)"]
        Checklist["Pre-Flight Checklist & Dossiê de Premissas<br/>(Validação Humana sem Viés de Preço)"]
        Prep --> Route --> Checklist
    end

    subgraph Engine["3. Motores Quantitativos (valuation_engine/)"]
        DCF["Fluxo A: DCF por FCFF / WACC<br/>(Concessões, Utilities, Telecom, Indústria)"]
        DDM["Fluxo B: Gordon (P/VP) & DDM<br/>(Bancos e Seguradoras)"]
        SOTP["Fluxo C: SOTP Intrínseco & Mercado<br/>(Holdings Puras e Mistas)"]
        ANS["Fluxo D: DDM Regulatório ANS<br/>(Operadoras de Saúde RN 569/22)"]
        Bazin["Módulo Transversal Décio Bazin<br/>(Tetos 6% e 8% Líquidos de IRRF s/ JCP)"]
        
        Checklist --> DCF & DDM & SOTP & ANS
        DCF & DDM & SOTP & ANS --> Bazin
    end

    subgraph Export["4. Blind Valuation (Write-Only JSON)"]
        Stdout["Terminal / Chat: Dossiê Censurado<br/>(Oculta Preço Justo, Teto e EV/NAV)"]
        JSON["Arquivo: valuations/&lt;TICKER&gt;_valuation.json<br/>(Single Source of Truth)"]
        Bazin --> Stdout
        Bazin --> JSON
    end

    subgraph WebApp["5. Web App & Backend (Oracle Cloud VPS)"]
        Front["Calculadora Reativa (Alpine.js)<br/>Modo Read-Only (SSOT) + Simulação"]
        API["Backend FastAPI<br/>(Auth JWT HttpOnly + CRUD + Proxy Brapi)"]
        DB[("SQLite (WAL Mode)<br/>Histórico Multi-Tenant")]
        Brapi["Brapi API<br/>(Cotações B3 em Tempo Real)"]

        JSON -->|"Importação JSON"| Front
        Front <-->|"REST API"| API
        API <--> DB
        API <-->|"httpx AsyncClient"| Brapi
    end
```

---

## Principais Diferenciais Técnicos

### 1. Pipeline Determinístico de Dados Contábeis (`cvm_fetcher.py` & `pdf_slicer.py`)
Para eliminar alucinações numéricas de LLMs e evitar a leitura bruta de PDFs de 200+ páginas na janela de contexto:
* **Extração Oficial CVM (`dados.cvm.gov.br`):** Faz download e cache local (`data/cvm_cache/`) dos arquivos ZIP de **DFP** (reconstruindo 3 exercícios fechados de DRE e DFC) e **ITR** ($t=0$), priorizando balanços consolidados (`con`) com fallback automático para individuais (`ind`).
* **Tratamento Contábil Automatizado:** Converte escalas monetárias (`MIL` vs. `UNIDADE`) para R$ Milhões, corrige anomalias de escala na composição do capital social ex-tesouraria, segrega **Dívida Bruta Financeira ex-IFRS 16** de **Passivos de Arrendamento (IFRS 16)** e extrai **Provisões Fiscais, Trabalhistas e Cíveis (CPC 25)**, **Passivos Atuariais** e **Ativos/Passivos Regulatórios**.
* **Slicer Cirúrgico de PDFs (`pdftotext -layout`):** Filtra sumários e páginas de baixa densidade numérica e aplica heurísticas de pontuação por regex temático para extrair apenas as 6 a 8 páginas críticas de *Releases de Resultados* (EBITDA-AL, CapEx, Guidance, RAB, ROE Recorrente, PDD/NPL, Sinistralidade) e Notas Explicativas.

### 2. Quatro Motores Matemáticos Especializados (`valuation_engine/`)
Implementados 100% com a biblioteca padrão do Python (sem dependências pesadas como Pandas/NumPy):
* **DCF por FCFF / WACC (`dcf.py`):** Suporta projeção por taxas explícitas ($g_1 \dots g_5$) ou vetor em **Curva "J"** (`--fluxos-explicitos`), **Valor Terminal por Anuidade Crescente Finita + Indenização de RAB** corrigida por IPCA para concessões com prazo contratual finito, recomposição do escudo fiscal dos juros pagos no FCO ($\text{Juros} \times (1 - 0,34)$), e dedução ortogonal de quase-dívidas com benefício fiscal de IRPJ/CSLL (34%) gerando cenários Base e Ajustado.
* **Gordon Growth & DDM Multiestágio (`ddm.py`):** Avalia Bancos e Seguradoras via $P/VP_{\text{Justo}} = (\text{ROE} - g) / (K_e - g)$ e DDM multiestágio com contabilidade **Clean Surplus** ($VPA_t = VPA_{t-1} + LPA_t - DPA_t$) e remuneração do capital retido na perpetuidade. Aplica ajuste gradual na margem de segurança conforme desvios de cobertura de PDD/NPL, sinistralidade e prazo de contratos *bancassurance*.
* **SOTP a Valor Intrínseco e de Mercado (`sotp.py`):** Avalia Holdings (ex: ITSA4) bloqueando o uso de cotações infladas de mercado como fallback para investidas principais (`ValueError`), harmoniza o Valor Presente das despesas administrativas (G&A) com o desconto estrutural de holding para evitar dupla penalização e deduz o vazamento tributário de PIS/COFINS (9,25%) sobre JCP recebido.
* **DDM Regulatório ANS (`saude.py`):** Modela Operadoras de Planos de Saúde puras (RN 569/2022) calibrando Sinistralidade Médica (MLR), retenção compulsória de capital baseada na expansão da receita ($\Delta \text{Receita} \times k_{\text{ANS}}$) e capitalização da retenção voluntária no *float* financeiro.
* **Métrica Previdenciária de Décio Bazin (`bazin.py`):** Módulo transversal que calcula os Preços Tetos de 6% e 8% e o *Yield-on-Cost* no Preço Teto do modelo sobre os proventos líquidos de IRRF (retendo 15% na fonte sobre a fração declarada em JCP).

### 3. Guardrails Anti-Alucinação e Modo Cego (*Blind Valuation*)
* **Auditoria de Recência e Ancoragem Macro:** A CLI exige obrigatoriamente `--ano-base`, `--trimestre-itr` e `--ntnb`, abortando a execução se o balanço estiver defasado (`ano_atual - ano_base > 1`).
* **Consistência Nominal (Equação de Fisher):** Calcula $R_{f,\text{nominal}} = (1 + \text{NTN-B})(1 + \text{IPCA}) - 1$, impõe pisos dinâmicos para WACC e $K_e$ e trava o crescimento perpétuo ($g_{\text{perp}}$) no teto estrutural.
* **Validação Vetorial de Crescimento ($g_1$):** Exige que a soma de `--decomposicao-g1` ($\text{IPCA} + \Delta\text{Volume} + \Delta\text{Share/Pricing}$) coincida com $g_1$ dentro de `0,05 p.p.`.
* **Blindagem no Terminal (`export.py`):** `print_dossier_summary()` omite todos os preços por ação, múltiplos justos derivados e valores patrimoniais consolidados no terminal, mantendo o JSON como *write-only* para o agente.

### 4. Backend FastAPI, Persistência e Governança Front-Back (SSOT)
* **Autenticação JWT em Cookie `HttpOnly` (`routers/auth.py`, `security.py`):** Login com verificação de hash **Bcrypt** e emissão de token JWT (`HS256`) em cookie `HttpOnly` (`samesite="lax"`), com suporte a sessão padrão (60 min) ou estendida (30 dias).
* **Persistência Isolada por Usuário (`routers/valuations.py`, `database.py`):** CRUD de valuations com **SQLAlchemy 2.0** e **SQLite** configurado com `PRAGMA journal_mode=WAL` e `PRAGMA synchronous=NORMAL`, além de auto-migração idempotente de schema na inicialização (`ensure_db_schema()`).
* **Proxy Assíncrono de Cotações (`routers/quotes.py`):** Rota `GET /api/quote/{ticker}` assíncrona usando `httpx.AsyncClient` para consultar a API da **Brapi** no backend sem expor o `BRAPI_TOKEN` no navegador.
* **Governança Single Source of Truth (`calculator.js`):** Ao importar um JSON gerado pela CLI, a calculadora em **Alpine.js** congela os preços calculados pelo motor Python (`importedPrecoJusto` e `importedPrecoTeto`), operando em modo *Read-Only* até que o usuário edite algum parâmetro para simular cenários em tempo real.

---

## Estrutura do Repositório

```text
├── .agents/skills/dcf-valuation/
│   └── SKILL.md                  # Instruções e regras de negócio da skill agêntica (4 Fases + Modo Cego)
├── valuation_engine/             # Motor quantitativo determinístico (100% Python stdlib)
│   ├── cvm_fetcher.py            # Extrator e parser contábil oficial da CVM (DFP e ITR)
│   ├── pdf_slicer.py             # Fatiador cirúrgico de Releases e Notas Explicativas (pdftotext)
│   ├── router.py                 # Roteador automático de metodologia por ticker/setor
│   ├── dcf.py                    # Motor Fluxo A: DCF por FCFF / WACC (Concessões, RAB, Curva J)
│   ├── ddm.py                    # Motor Fluxo B: Gordon (P/VP) & DDM Multiestágio (Bancos/Seguros)
│   ├── sotp.py                   # Motor Fluxo C: SOTP a Valor Intrínseco e Mercado (Holdings)
│   ├── saude.py                  # Motor Fluxo D: DDM Regulatório ANS (Operadoras de Saúde)
│   ├── bazin.py                  # Cálculo transversal de Preços Tetos de Décio Bazin (6% e 8%)
│   └── export.py                 # Exportação JSON padronizada e impressão de dossiê em Modo Cego
├── routers/                      # Rotas da aplicação FastAPI
│   ├── auth.py                   # POST /login e POST /logout (Bcrypt + JWT HttpOnly)
│   ├── valuations.py             # GET, POST e DELETE /valuations (isolados por usuário)
│   ├── quotes.py                 # GET /api/quote/{ticker} (Proxy assíncrono para Brapi API)
│   └── pages.py                  # GET / (Renderização SSR Jinja2 condicional ao cookie JWT)
├── frontend/                     # Interface Web
│   ├── static/calculator.js      # Estado reativo Alpine.js, importação JSON (SSOT) e simulador
│   ├── static/style.css          # Estilização da interface
│   └── templates/                # Templates Jinja2 (login.html, calculator.html e parciais)
├── tests/
│   └── test_valuation_engine.py  # Suíte de testes unitários automatizados (unittest)
├── valuation_cli.py              # CLI unificada (prepare, route, dcf, financials, holding, saude)
├── create_user.py                # CLI administrativo para gestão de usuários no SQLite
├── main.py                       # Ponto de entrada FastAPI, middlewares e montagem de rotas
├── database.py                   # Configuração SQLAlchemy, SQLite WAL e migração leve
├── models.py                     # Modelos ORM (UserDB e ValuationDB)
├── schemas.py                    # Contratos de validação Pydantic v2
├── security.py                   # Validação de cookie e decodificação JWT
├── Dockerfile                    # Build enxuto com Python 3.11-slim e binário estático do uv
├── docker-compose.yml            # Orquestração de containers (API + Caddy) com limites de memória
└── Caddyfile                     # Reverse proxy, HTTPS automático, compressão zstd/gzip e /static
```

---

## Como Executar

### Pré-requisitos
* **Python 3.11+** e gerenciador de pacotes **[uv](https://docs.astral.sh/uv/)** (ou `pip`)
* `poppler-utils` (`pdftotext`) instalado no sistema (opcional, utilizado pelo `pdf_slicer.py` para fatiamento de PDFs locais em `reports/`)

### 1. Instalação Local
```bash
# Instalar dependências com uv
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

### 3. Utilizar a CLI do Motor de Valuation
```bash
# 1. Identificar a metodologia recomendada para um ativo
uv run python valuation_cli.py route --ticker SAPR4

# 2. Extrair dados contábeis oficiais da CVM (DFP/ITR) e fatiar PDFs de reports/
uv run python valuation_cli.py prepare --ticker SAPR4

# 3. Executar um valuation (ex: DCF por FCFF em Modo Cego)
uv run python valuation_cli.py \
  --ano-base 2025 --trimestre-itr 2 --ntnb 6.5 \
  dcf --ticker SAPR4 \
  --fco 2850.0 --juros-pagos 420.0 --capex-projetado 1650.0 \
  --taxas 7.5 6.5 5.5 4.5 4.0 \
  --wacc 11.2 --cresc-perp 3.5 \
  --divida-liq 4800.0 --passivos-contingentes 650.0 \
  --num-acoes 1511.2 --margem 20.0 \
  --dpa 0.95 --pct-jcp 60.0 \
  --decomposicao-g1 3.5 2.0 2.0
```

### 4. Executar a Suíte de Testes Automatizados
```bash
uv run python -m unittest discover -s tests -v
```

### 5. Deploy em Produção (Docker Compose + Caddy)
```bash
docker compose up -d --build
```
