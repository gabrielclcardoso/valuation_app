---
name: dcf-valuation
description: Analyzes Brazilian public companies (B3) using specialized fundamentalist valuation models (DCF por FCFF para Concessões/Infra, Gordon & DDM para Bancos/Seguradoras, SOTP Intrínseco para Holdings, e DDM Regulatório para Operadoras de Saúde), following a strict 4-phase blind methodology, and outputs a ready-to-use JSON file for the valuation app.
---

# Valuation Fundamentalista para Ações Brasileiras (B3)

Esta skill guia o agente na execução completa do processo de Valuation para empresas listadas na B3, com foco em **empresas de infraestrutura, dividendos e previdenciárias**, utilizando a **CLI Schema-First (`valuation_cli.py`)** onde o motor Python (`valuation_engine/`) é a **Única Fonte da Verdade (SSOT)**. O fluxo garante rigor contábil, validação pré-cálculo em Modo Cego (`validate`) e exportação canônica em JSON (`ValuationResult`) para a Calculadora Web.

---

## 🧭 Fase 0: Roteamento Inteligente de Metodologia & Descoberta de Schema

Antes de iniciar qualquer coleta, identifique o modelo canônico (`modelo`) e o contrato Pydantic v2 da empresa:

```mermaid
flowchart TD
    Inicio["Identificação do Ativo (Ticker / Setor)"] --> Route["CLI: valuation_cli.py route --ticker &lt;TICKER&gt;"]
    Route -->|"Concessões, Saneamento, Energia, Telecom, Indústria, Hospitais"| FluxoA["Fluxo A: dcf_fcff (WACC)"]
    Route -->|"Bancos e Seguradoras / Corretoras (ITUB, BBAS, BBDC, BBSE, CXSE)"| FluxoB["Fluxo B: gordon_ddm (Ke)"]
    Route -->|"Holdings Puras e Mistas (ITSA4, BRAP4)"| FluxoC["Fluxo C: sotp_holding (SOTP Intrínseco)"]
    Route -->|"Operadoras de Saúde ANS Puras (BradSaúde/SAUD3, ODPV3)"| FluxoD["Fluxo D: saude_ans (DDM Regulatório ANS)"]
    FluxoA & FluxoB & FluxoC & FluxoD --> Schema["CLI: valuation_cli.py schema &lt;modelo&gt;"]
```

> [!TIP]
> Execute a triagem determinística e inspecione o JSON Schema vivo do contrato de entrada:
> ```bash
> .venv/bin/python valuation_cli.py route --ticker <TICKER> [--setor "<SETOR>"]
> .venv/bin/python valuation_cli.py schema <dcf_fcff|gordon_ddm|sotp_holding|saude_ans|wacc>
> ```
> Se omitir o argumento em `schema`, a CLI imprime todos os 5 schemas Pydantic v2 (`dcf_fcff`, `gordon_ddm`, `sotp_holding`, `saude_ans`, `wacc`).

* **Fluxo A — `dcf_fcff` (DCF por FCFF / WACC):**
  * Saneamento (SAPR4, SBSP3, CSMG3), Energia Elétrica (ALUP11, CPFE3, EGIE3, TAEE11), Telecom (TIMS3, VIVT3), Rodovias/Logística (CCRO3, ECOR3, STBP3), Indústria (WEGE3, TUPY3), Hospitais e Redes de Diagnóstico (RDOR3, FLRY3).
* **Fluxo B — `gordon_ddm` (Gordon Growth & DDM Clean Surplus):**
  * Bancos (ITUB4, BBAS3, BBDC4, SANB11) e Seguradoras/Bancassurance (BBSE3, CXSE3).
  * *Fundamento:* A dívida/depósitos faz parte da operação e o caixa livre que chega ao acionista é limitado pelo Índice de Basileia ou Margem de Solvência da Susep. Usa-se $K_e$ (Custo do Capital Próprio) em vez de WACC.
* **Fluxo C — `sotp_holding` (SOTP a Valor Intrínseco):**
  * Holdings (ITSA4, BRAP4, SIMH3).
  * *Fundamento Anti-Bolha:* Para evitar herdar eventuais cotações de mercado infladas das controladas (ex: se Itaú estiver caro na bolsa), o modelo calcula tanto o **SOTP a Valor de Mercado** quanto o **SOTP a Valor Intrínseco** (utilizando `valuation_ref.valuation_json_path` apontando para o `ValuationResult` da investida, preservando 100% do Modo Cego).
* **Fluxo D — `saude_ans` (DDM Regulatório ANS RN 569/2022):**
  * Operadoras de Planos de Saúde puras com provisões técnicas (BradSaúde/SAUD3, ODPV3).
  * *Atenção:* Operadoras verticalizadas (com hospitais próprios, ex: HAPV3) são PROIBIDAS de usar `saude_ans`. Elas devem obrigatoriamente usar `dcf_fcff` para capturar o impacto real do CapEx físico e da depreciação no fluxo de caixa.
  * *Fundamento:* Calibra a Sinistralidade Médica (MLR), o rendimento do *float* das provisões técnicas (separado dos juros da dívida) e a retenção de lucros exigida pela Margem de Solvência da ANS.

---

## 📋 As 4 Fases de Execução (Pipeline Schema-First de 6 Subcomandos)

Resumo do fluxo completo via CLI:
`prepare` $\rightarrow$ `route` $\rightarrow$ `schema` $\rightarrow$ `wacc` $\rightarrow$ `validate` $\rightarrow$ `run`

### Fase 1: Coleta Determinística CVM + Slicer Cirúrgico e Pre-Flight Checklist (Isolando Fatos)

> [!IMPORTANT]
> **PASSO ZERO OBRIGATÓRIO — PIPELINE PROGRAMÁTICO (`valuation_cli.py prepare`):**
> Antes de qualquer busca manual em PDFs ou na web, execute **OBRIGATORIAMENTE** o comando de preparação determinística da CLI:
> ```bash
> .venv/bin/python valuation_cli.py prepare --ticker <TICKER> [--ano-dfp N] [--ano-itr N] [--trimestre 1..4] [--sem-pdf] [--out-json <path>]
> ```
> **O que este comando faz automaticamente por você (Zero Alucinação e Zero Gasto de Contexto):**
> 1. **Extração Contábil Oficial CVM (`dados.cvm.gov.br`):** Baixa e faz cache em `data/cvm_cache/` dos arquivos ZIP oficiais de **DFP** ($T$ e $T-1$, cobrindo a série histórica comparativa de **3 anos fechados**: $T-2, T-1, T$) e **ITR** mais recente ($t=0$), tratando automaticamente empresas sem subsidiárias consolidadas (`con` $\to$ fallback `ind`) e escalas de ações (`UNIDADE` vs `MILHAR`).
> 2. **Tabelas Prontas para o JSON Spec (em R$ Milhões):** Entrega de forma 100% determinística:
>    * **Capital Social Ex-Tesouraria (`num_acoes` / `num_acoes_holding`)**: Ações ON, PN e Total líquidas de tesouraria.
>    * **Balanço Patrimonial ($t=0$)**: `Caixa e Liquidez Imediata`, `Dívida Bruta Ex-IFRS 16`, `Passivo de Arrendamento (IFRS 16)` segregado, `Dívida Líquida Ex-IFRS 16` (`divida.divida_financeira_liquida` com `telecom.ifrs16_expurgado: true`), `Dívida Líquida Com IFRS 16` (`divida.divida_financeira_liquida` padrão), `Provisões Fiscais/Trabalhistas/Cíveis (CPC 25)` (`divida.passivos_contingentes`) com sugestão de `divida.pct_contingencia_dedutivel`, `Passivo Atuarial` (`divida.outros_passivos`), `Passivo Regulatório Líquido` (`divida.passivos_regulatorios`), `PL Controlador` e `VPA Controlador (vpa)`, além da visão **Controladora Individual (`IND`)** para Holdings SOTP (`divida_liquida_holding` e `despesas_adm_holding`).
>    * **Série Histórica de 3 Anos de DRE e DFC + Vetores Prontos**: `Receita Líquida`, `EBIT`, `D&A`, `EBITDA Contábil`, `Lucro Líquido Controlador`, `ROE Contábil`, `FCO`, `Juros Pagos (FCO vs Financiamento)`, `Juros e Principal de Arrendamento Pagos`, `CapEx Caixa`, `Dividendos/JCP Pagos e Recebidos`, e os vetores prontos de `growth_context.historico_fcf` e `growth_context.cagr_historico` (tanto com quanto sem IFRS 16).
> 3. **Fatiamento Cirúrgico de PDFs Locais (`reports/`):** Localiza automaticamente os PDFs da empresa em `reports/` (priorizando **Releases de Resultados** para métricas gerenciais como `EBITDA-AL`, `FCOL`, `RAB`, `ROE Recorrente`, `PDD/NPL`, `Sinistralidade`, `Guidance`, e fatiando **apenas as Notas Explicativas críticas** de eventuais ITR/DFP presentes, ignorando 95% das páginas irrelevantes).
> * **PROIBIÇÃO DE VARREDURA CEGA EM PDFs:** É **TERMINANTEMENTE PROIBIDO** rodar múltiplos comandos manuais de `pdftotext` + `grep` cegos em PDFs de DFP/ITR de 200 páginas para procurar Balanço, DRE, DFC ou Quantidade de Ações quando o comando `prepare` já extraiu esses números diretamente da CVM. Use os PDFs de `reports/` (via saída do `prepare` ou consulta pontual) apenas para indicadores gerenciais não-padronizados pela CVM ou detalhes específicos de notas explicativas.

> [!WARNING]
> **REGRA DE ATUALIDADE TEMPORAL E CHECKLIST OBRIGATÓRIO (ANTI-DESATUALIZAÇÃO):**
> * **Verifique o ano civil atual antes de pesquisar:** Execute `date` ou leia a metadata do sistema.
> * **NUNCA chumbe anos passados nas buscas iniciais** (ex: NUNCA pesquise termos fixos como `"DFP 2024"` ou `"4T24"` antes de saber o ano corrente).
> * **Protocolo Inteligente de Coleta Documental (`CVM prepare` + `reports/` sem Travamento Rígido):**
>   Combine os dados oficiais extraídos pelo comando `prepare` (CVM) com os Releases/documentos em `reports/` (ou RI oficial caso `reports/` esteja vazio):
>   1. **Fechamento Anual (`CVM DFP` + `Release 4T` quando disponível):**
>      * Use a **série histórica de 3 anos da CVM** gerada pelo `prepare` para as rubricas contábeis exatas exigidas pelo JSON (`fcff_componentes.fco`, `fcff_componentes.juros_pagos`, `fcff_componentes.capex_projetado`, `growth_context.historico_fcf`).
>      * Use o **Release 4T** (ou Relatório da Administração) para conciliar métricas gerenciais (`EBITDA-AL`, `FCOL pós-leasing`, `RAB Líquida Total`, `ROE Recorrente`).
>   2. **Tendência Operacional Recente (`CVM ITR` + `Release do Trimestre Mais Recente`):**
>      * Extraia a dinâmica do exercício corrente: `ROE recorrente recente`, `Cobertura de PDD (NPL 90+)`, `Sinistralidade (MLR)`, `RAB atualizada` e guidance.
>   3. **Posição Patrimonial em $t=0$ e Notas Explicativas (`CVM ITR` + Notas Recortadas pelo `prepare`):**
>      * Utilize o Balanço Patrimonial do ITR mais recente extraído da CVM ($t=0$: `Dívida Líquida Ex-IFRS 16` vs `Com IFRS 16`, `VPA`, `Ações ex-Tesouraria`, `Provisões CPC 25`, `Passivo Atuarial`, `Passivo Regulatório`) e valide os detalhes nas Notas Explicativas recortadas pelo `prepare`.
>   * **Regra Anti-Falso Hard Stop:** Como o comando `prepare` já obtém `DFP` (3 anos) e `ITR` diretamente da CVM, **NUNCA** interrompa o valuation exigindo que o usuário baixe PDFs de DFP ou ITR se a CVM já retornou os dados contábeis! Caso falte apenas um dado gerencial específico (ex: `RAB`, `PDD/NPL` ou `Sinistralidade`) e não haja Release em `reports/`, busque-o pontualmente na web/RI ou solicite apenas o **Release de Resultados** correspondente.
> * **[OBRIGATÓRIO] PRE-FLIGHT CHECKLIST DE EVIDÊNCIA:** Antes de rodar `validate` e `run`, imprima no chat um bloco chamado **"Evidência de Recência"** listando: Código CVM / data-base extraídos via `valuation_cli.py prepare`, arquivos lidos em `reports/`, Ano Base do DFP (`audit.ano_base`) e Trimestre do ITR (`audit.trimestre_itr`). O motor (`valuation_engine/steps/audit.py`) rejeita payloads sem `audit` válido ou com `ano_atual - audit.ano_base > 1`.

> [!CAUTION]
> **[HARD STOP] PROTOCOLO DE FALLBACK (ANTI-ALUCINAÇÃO EXTREMA):** Se após rodar `valuation_cli.py prepare --ticker <TICKER>`, verificar a pasta `reports/` e realizar a busca complementar no site de RI você NÃO conseguir obter um indicador gerencial indispensável para o modelo:
> 1. **PARE IMEDIATAMENTE.**
> 2. NÃO adivinhe números, NÃO interpole, e NÃO use dados de portais secundários ou agregadores (ex: StatusInvest, Fundamentus, Yahoo Finance).
> 3. Avise o usuário **ESPECIFICANDO EXATAMENTE** qual documento gerencial ele deve colocar em `reports/` (preferencialmente o **Release de Resultados** do último trimestre ou do 4T): *"Os dados contábeis da CVM foram carregados, mas para calibrar [INDICADOR GERENCIAL] sem alucinar, por favor coloque o PDF do Release de Resultados [PERÍODO] na pasta `reports/` e me avise."*
> 4. Aguarde a confirmação explícita do usuário antes de passar para a Fase 2.

#### 1.1 Levantamento Histórico Obrigatório (3 a 5 Anos - Anti-Distorção de Base):
* Colete a série histórica de **Receita Líquida, EBITDA e Fluxo de Caixa Livre da Firma (FCFF)** dos últimos 3 exercícios fechados.
* **[ATENÇÃO - REGRA DO FCFF]:** A fórmula matemática para calcular o FCFF requer somar o benefício fiscal da dívida de volta ao FCO antes de deduzir o CapEx. O Motor Python (`valuation_engine/steps/normalization.py`) fará essa conta automaticamente sem erros: basta preencher `fcff_componentes` (`fco`, `juros_pagos`, `capex_projetado`, `juros_pagos_no_fco`, `aliquota_ir_csll`). NUNCA calcule o FCFF mentalmente usando apenas "FCO - CapEx" ou haverá dupla penalização da dívida. *(Ressalva CPC 03 / IAS 7: Caso as demonstrações contábeis da empresa classifiquem os Juros Pagos no Fluxo de Financiamento em vez do Fluxo Operacional, o FCO já está antes dos juros; nesse caso, defina `"juros_pagos_no_fco": false` no JSON para evitar dupla contagem).*
* **[TRAVA ANTI-ALMOÇO GRÁTIS DO IFRS 16 (`telecom.ifrs16_expurgado: true`)]:** Em empresas de Telecomunicações (`TIMS3`, `VIVT3`, `OIBR3`), Varejo ou Logística onde o passivo de arrendamento (IFRS 16) é expurgado da Dívida Líquida via `telecom.ifrs16_expurgado: true`:
  1. Você é **OBRIGADO a deduzir de `fcff_componentes.fco` todos os pagamentos anuais de principal e de juros dos arrendamentos (leases)** (que na DFC contábil ficam alocados nas *Atividades de Financiamento*), utilizando o **FCO Após Arrendamentos (FCO-AL)**. Se o passivo de leasing sai da dívida mas o aluguel das torres não sai do FCO, a infraestrutura fica "de graça" e infla o Valuation.
  2. **NUNCA** inclua os juros pagos sobre passivos de arrendamento em `fcff_componentes.juros_pagos` (informe estritamente os juros de dívida financeira bancária/debêntures).
  3. Concilie o $FCFF_0$ resultante ($\text{FCO-AL} - \text{CapEx}$) com o **Fluxo de Caixa Operacional Livre (FCOL) gerencial** reportado no Release de Resultados, normalizando eventuais alíquotas de IR/CSLL caixa atipicamente baixas por benefícios não recorrentes.
* Calcule a média histórica do FCFF e o CAGR histórico de 3 anos (ou utilize o vetor `growth_context.historico_fcf` impresso pelo `prepare`).
* Identifique distorções não recorrentes: créditos tributários extraordinários, precatórios recebidos, descompassos temporários de capital de giro (NCG/CVA) ou M&A inorgânico.

#### 1.2 Diagnóstico da Dinâmica Concorrencial & Market Share:
Antes de arbitrar o crescimento, classifique a empresa em um dos regimes de `growth_context.market_share_dinamica` (`"estavel"`, `"ganho"`, `"perda"`, `"monopolio_regulado"`):
1. **Oligopólios Racionais (`"estavel"`, ex: Telecomunicações — TIMS3, VIVT3; Grandes Bancos):**
   * Fatia de mercado (*Volume Share*) cristalizada. Guerras predatórias de preços destroem margem.
   * Premissa de mercado: **Market share em volume estável** (acompanha crescimento demográfico/PIB). O ganho real vem de **ARPU / Value Share** (migração de planos, 5G, valor agregado).
2. **Monopólios Naturais / Concessões Reguladas (`"monopolio_regulado"`, ex: Saneamento, Transmissão Elétrica — SAPR4, SBSP3, TAEE11):**
   * Área de atendimento exclusiva contratual (sem concorrência de varejo).
   * O crescimento vem da **expansão da Base de Ativos Regulatórios (RAB)**, metas contratuais do marco legal e reajuste inflacionário das tarifas.
3. **Setores Concorrenciais Abertos / Indústria (`"ganho"` / `"estavel"` / `"perda"`, ex: WEGE3, TUPY3):**
   * Empresas com fortes vantagens competitivas (*moats*) podem sustentar taxas acima do PIB através de ganho contínuo de market share doméstico e internacional.

#### 1.3 Levantamento Patrimonial e Quase-Dívidas Obrigatório:
* **Dívida Financeira e Caixa:** Colete a dívida bancária bruta e disponibilidades no último balanço. Em empresas de telecom e logística, isole a dívida estritamente financeira dos arrendamentos IFRS 16 (que já reduzem o EBITDA-AL e o FCO-AL).
* **Varredura de Contingências (CPC 25 / IAS 37):** Acesse a nota explicativa de Provisões. Identifique o saldo total de contingências com probabilidade de perda provável (cíveis, fiscais, trabalhistas e ambientais) e déficits atuariais de aposentadoria/saúde para alimentar obrigatoriamente `divida.passivos_contingentes`, `divida.pct_contingencia_dedutivel` e `divida.outros_passivos`.

---

### Fase 2: Coleta de Variáveis Conforme o Modelo

> [!CAUTION]
> **REGRA DE ANUALIZAÇÃO OBRIGATÓRIA (ANTI-ESMAGAMENTO):** Todos os inputs financeiros (FCFF, Lucro, Receita) e taxas de rentabilidade (ROE, ROIC) fornecidos no JSON **DEVEM estar em base ANUAL (12 meses / TTM)**. Se você extrair o lucro ou fluxo de caixa de apenas um trimestre ou semestre (ex: 1S26), você é OBRIGADO a anualizá-lo antes de preencher o payload. Inserir um ROE trimestral (ex: 5%) contra um Custo de Capital anual (ex: 15%) vai esmagar o Preço Justo e destruir a matemática do Valuation.

#### Para Fluxo A (`dcf_fcff` — Concessões, Utilities, Telecom e Indústria):
1. **FCO Bruto e CapEx (`fcff_componentes`):** Segregar CapEx de Sustentação, Expansão Remunerada (RAB) e CapEx Não Oneroso (obrigações compulsórias sem remuneração tarifária). Se o CapEx de Expansão estiver em pico cíclico e você projetar crescimento real próximo de zero na anuidade/perpetuidade, normalize o CapEx ou reflita o ganho tarifário correspondente da expansão da RAB em `taxas_crescimento`.
2. **Dívida Financeira Líquida (`divida.divida_financeira_liquida`):** Dívida Bruta menos Caixa e Aplicações do último ITR (isolando passivos de arrendamento operacional IFRS 16 quando o fluxo já é deduzido de leasing via FCO-AL e `telecom.ifrs16_expurgado: true`).
3. **Quase-Dívidas, Passivos Contingentes e Passivos Regulatórios (Checklist Mandatório):**
   * É **OBRIGATÓRIO** pesquisar nas Notas Explicativas do DFP/ITR a linha de *Provisões para Processos Judiciais e Administrativos (Cíveis, Trabalhistas, Fiscais e Ambientais)* com risco de perda provável e *Passivos Atuariais*.
   * O campo `divida.passivos_contingentes` NUNCA deve ser deixado em zero sem que o agente declare explicitamente em `audit.justificativa` que consultou as demonstrações e a empresa não possui processos judiciais provisionados relevantes.
   * **Passivos Regulatórios (`divida.passivos_regulatorios`):** O motor Python (`valuation_engine/steps/bridge.py`) aplica automaticamente o benefício fiscal de `divida.aliquota_ir_csll` (padrão 34%) sobre `divida.passivos_contingentes` (conforme `divida.pct_contingencia_dedutivel`) e sobre `divida.passivos_regulatorios` positivos (ex: devoluções tarifárias ou CapEx não oneroso determinados por agências reguladoras como Agepar/ANEEL). Nunca pré-abata manualmente os 34% para não duplicar o escudo fiscal, mas desconte a Valor Presente caso a obrigação regulatória seja desembolsada ao longo de vários anos sem correção pela Selic/CDI.
4. **Base Acionária (`num_acoes`):** Total de ações emitidas líquidas de tesouraria (Milhões).
5. **DPA Projetado (`dpa_projetado` e `pct_jcp`):** Dividendo por ação esperado e percentual em JCP para métricas de Décio Bazin (6% e 8%).
6. **Parâmetros de Concessão e RAB em Moeda Base ($t=0$) (`concessao`):** Para concessões com prazo finito (rodovias, distribuição, saneamento contratual), preencha `concessao.prazo_concessao_anos` e `concessao.rab_indenizavel_mi`, além de `alavancagem_otima_pct` (`Dívida / (Dívida + Equity)` em %).
   * **[ATENÇÃO - NÃO INFLACIONE A RAB MANUALMENTE]:** Informe `concessao.rab_indenizavel_mi` estritamente em **moeda da data-base ($t=0$)**. O motor Python (`valuation_engine/steps/discounting.py`) já capitaliza a RAB pela inflação ($\text{IPCA}$) ao longo de todo o prazo da concessão antes de descontá-la pelo WACC nominal. Além disso, capture a **RAB Líquida Regulatória Total** indenizável no encerramento (e não apenas a fração já bifurcada no Ativo Financeiro IFRS se houver relevante conversão de CapEx/Intangível em curso).

#### 🧭 Subfase 2.1: Triângulo de Validação do Crescimento ($g$) e Base ($FCFF_0$)
Para evitar arbitrariedade nas taxas projetadas (`taxas_crescimento`: $[g_1, \dots, g_5]$), preencha `growth_context`:
* **Âncora 1: Normalização do Ano-Base ($FCFF_0$):**
  Informe `growth_context.historico_fcf` (os últimos 3 anos fechados). O motor compara o $FCFF_0$ recente com a média histórica; se o desvio superar 25%, emite alerta exigindo justificativa estrutural ou normalização.
* **Âncora 2: Teste de Coerência Histórica (CAGR 3A):**
  A taxa inicial $g_1$ não deve superar o CAGR histórico (`cagr_historico` calculado automaticamente a partir de `historico_fcf` quando não informado) sem gatilho comprovado.
* **Âncora 3: Decomposição Vetorial da Taxa Inicial ($g_1$):**
  Preencha `growth_context.decomposicao_g1` como uma lista `[IPCA, Volume_Setor, Market_Share_Pricing]`:
  $$g_1 = \underbrace{\text{IPCA Esperado}}_{\text{Repasse Inflacionário}} + \underbrace{\Delta \text{Volume Setor/PIB}}_{\text{Crescimento da Indústria}} + \underbrace{\Delta \text{Market Share / Pricing Power}}_{\text{Diferencial Competitivo}}$$
  *(Atenção: A soma aritmética dos 3 vetores de `decomposicao_g1` deve coincidir com `taxas_crescimento[0]` com tolerância máxima de 0,05 p.p., sob pena de rejeição com `ValueError` pelo motor Python).*
* **Trajetória de Convergência Monotônica:**
  As taxas explícitas ($g_1, g_2, \dots, g_5$) devem decair de forma suave e contínua, convergindo para `cresc_perp` ($\le 1,5$ p.p. de distância no último ano).

#### Para Fluxo B (`gordon_ddm` — Bancos e Seguradoras):
1. **VPA (`vpa`):** Patrimônio Líquido atribuído aos controladores dividido pelo número exato de ações ex-tesouraria (`num_acoes`) no último ITR.
2. **ROE Sustentável (`roe`, em %):** Rentabilidade recorrente gerencial normalizada pelo ciclo de crédito. Evite submeter incumbentes privados com ganho estrutural de eficiência digital (`ITUB4`) a cortes cegos de médias de 10 anos (`roe_10a`) que incluam recessões severas sem ponderar o patamar recorrente atual.
3. **Custo de Capital Próprio (`ke`, em %):** Calculado via `valuation_cli.py wacc` (CAPM nominal BRL: $R_f + \beta \times ERP + \text{Spread Estatal}$).
4. **Payout Sustentável (`payout`, em %):** Compatível com a folga do Índice de Basileia (CET1) / capital mínimo regulatório.
5. **Indicadores Cíclicos Opcionais:** `pdd_atual`, `pdd_media_5a` (bancos); `sinistralidade_atual`, `sinistralidade_media_5a`, `prazo_acordo_anos` (seguradoras), com `modo_penalizacao` (`"gradual"` ou `"estrito"`).
* **Âncora 1: Coerência Obrigatória entre Retenção Contábil e Rampa de Crescimento ($g_{\text{org}} = ROE \times (1 - \text{Payout})$):**
  * **TRAVA OBRIGATÓRIA DE `taxas_crescimento_dpa` EM BANCOS E SEGURADORAS:** Sempre que o crescimento sustentável orgânico implícito na retenção de lucros ($g_{\text{org}} = \text{ROE} \times (1 - \text{Payout})$) superar $g_{\text{perp}} + 2,0\text{ p.p.}$ (por exemplo, um banco com $\text{ROE} = 20,5\%$ e $\text{Payout} = 55\%$ retém $45\%$ do lucro e cresce o patrimônio a $g_{\text{org}} = 9,22\%\text{ a.a.}$), **É ESTRITAMENTE PROIBIDO omitir `taxas_crescimento_dpa` no JSON**. Rodar um banco de alta retenção sem `taxas_crescimento_dpa` assume crescimento real zero ($g = 3,5\%$) desde o Ano 1 e confisca os lucros retidos nos primeiros 5 anos.
  * Em seguradoras com payout de ~90% e ROE de ~33%, a retenção de 10% sustenta um crescimento patrimonial orgânico de ~3,3% a.a. Crescimentos de curto prazo acima disso exigem modelagem da rampa de 5 anos via DDM multiestágio (`taxas_crescimento_dpa`).
* **Âncora 2: Distinção de Estrutura Societária (Asset-Light vs. Capitalizada):**
  Não confunda a rentabilidade de holdings *asset-light* puras (ex: BBSE3, VPA baixo, ROE de 80%+ por baixo capital imobilizado) com holdings de seguros com patrimônio líquido retido e ágio de parcerias societárias (ex: CXSE3, VPA de ~R$ 4,60, ROE de 30%-35%).

#### Para Fluxo C (`sotp_holding` — Holdings como Itaúsa):
1. **Participações (`participacoes`):** Lista de objetos com `nome`, `ticker`, `quantidade_acoes` (em milhões), `preco_mercado`, `dpa_esperado` e **`valuation_ref: {"valuation_json_path": "valuations/<TICKER_INVESTIDA>_valuation.json"}`** (ou `preco_justo_intrinseco` quando não derivado de arquivo).
2. **Dívida Líquida da Holding (`divida_liquida_holding`):** Debêntures e notas promissórias da controladora individual menos seu caixa próprio.
3. **Despesas Administrativas (`despesas_adm_holding`) & Custo de Capital (`ke_holding`):** Custos anuais de estrutura da holding (descontados em perpetuidade e harmonizados com `deduzir_despesas_do_desconto: true`).
4. **Desconto de Holding Estrutural (`desconto_holding_pct`):** Média histórica (geralmente entre 18% e 22%).

#### Para Fluxo D (`saude_ans` — Operadoras de Saúde ANS):
1. **Receita Líquida (`receita_liquida`):** Contraprestações emitidas de planos de saúde (R$ Mi).
2. **MLR (`sinistralidade_mlr_pct`) e Despesas Operacionais (`despesas_adm_comerciais_pct`):** Eventos indenizáveis / Receita Líquida e Despesas Administrativas + Comerciais / Receita Líquida (%).
3. **Resultado Financeiro Segregado:** `ganhos_float` (rendimento do *float* das reservas técnicas, que escala com a receita) e `despesas_juros_fixa` (juros da dívida, que permanecem fixos nos anos explícitos). O motor (`valuation_engine/steps/discounting.py`) projeta as duas dinâmicas separadamente.
4. **Retenção ANS (`exigencia_capital_ans_pct`) e Payout (`payout_sustentavel_pct`):** Fator $k$ de capital regulatório retido sobre a expansão da receita e percentual de distribuição do lucro distribuível pós-ANS (`reinvestir_retencao_voluntaria_no_float: true` por padrão).
5. **Custo de Capital Próprio (`ke`)** e opcionalmente `taxas_crescimento_receita`.

---

### Fase 3: Parâmetros Macroeconômicos Padronizados (NTN-B, Ke e WACC via `valuation_cli.py wacc`)

* **Taxa Livre de Risco Real ($R_{f,\text{real}}$):** ETTJ Tesouro IPCA+ (NTN-B) com vencimento de **10 anos** (ex: Tesouro IPCA+ 2035). O uso desta maturidade específica é OBRIGATÓRIO para garantir consistência comparativa entre todos os valuations da carteira.
* **Inflação Esperada (`ipca`):** Mediana do Relatório Focus (Meta de Inflação de longo prazo, padrão `3.5`).
* **Equity Risk Premium (`erp`):** Entre 5,0% e 6,5% (padrão institucional: `5.5`).
* **Spread de Governança / Risco Estatal (`spread_estatal`):** `+1.0` para empresas de controle estatal ou subsidiárias controladas pela União/Estados (ex: CXSE3, BBSE3, BBAS3, SAPR4). Empresas privadas: `0.0`.

#### Custo de Capital Próprio ($K_e$) e WACC: Tabela Setorial de Betas Vinculantes (SSOT)
Calcule **sempre via Python** usando o subcomando `wacc`:
```bash
.venv/bin/python valuation_cli.py wacc \
  --ntnb <NTNB_10A> --ipca <IPCA> --beta <BETA_SETORIAL> \
  --erp 5.5 --spread-estatal <0.0_OU_1.0> \
  [--kd-bruto <KD_BRUTO> --aliquota-ir 34.0 --equity-ratio <E_SOBRE_D_MAIS_E_PCT>]
```
Fórmula CAPM nominal interna: $R_{f,\text{nominal}} = (1 + R_{f,\text{real}}) \times (1 + \text{Inflação}) - 1$, $K_e = R_{f,\text{nominal}} + (\beta \times ERP) + \text{Spread Estatal}$.

| Setor / Natureza do Negócio (`sector_key`) | Beta Vinculante ($\beta$) | Spread Estatal | Empresas de Referência |
| :--- | :---: | :---: | :--- |
| **Seguradoras & Bancassurance Privadas** (`seguradora_privada`) | 0,40 | 0,00% | PSSA3 |
| **Seguradoras & Bancassurance Estatais** (`seguradora_estatal`) | 0,40 | +1,00% | **BBSE3, CXSE3** |
| **Concessões de Energia e Saneamento Privadas** (`concessao_privada`) | 0,50 | 0,00% | ALUP11, CPFE3, EGIE3, TAEE11 |
| **Concessões de Saneamento e Energia Estatais** (`concessao_estatal`) | 0,50 | +1,00% | SAPR4, CSMG3, CMIG4 |
| **Telecomunicações Privadas (Oligopólio Maduro)** (`telecom_privada`) | 0,65 | 0,00% | **TIMS3, VIVT3** |
| **Bancos Comerciais Privados** (`banco_privado`) | 0,75 | 0,00% | ITUB4, BBDC4, SANB11 |
| **Bancos Comerciais Estatais** (`banco_estatal`) | 0,75 | +1,00% | **BBAS3** |
| **Indústria de Bens de Capital e Varejo** (`industria_varejo`) | 1,00 | 0,00% | WEGE3, TUPY3 |

*Aviso de Governança:* Nenhuma análise isolada pode alterar o Beta setorial ou o Spread Estatal acima sem autorização expressa do usuário. Isso garante que a diferença de Preço Justo entre ativos reflita 100% a sua geração real de caixa/lucro, e não discrepâncias arbitrárias de premissas de risco.

> [!IMPORTANT]
> **REGRA DE CONSISTÊNCIA NOMINAL (PROIBIDO MISTURAR REAL E NOMINAL):**
> Todos os inputs inseridos no JSON (`wacc`, `ke`, `ke_holding`, `taxas_crescimento`, `taxas_crescimento_dpa`, `taxas_crescimento_receita`, `cresc_perp`) DEVEM obrigatoriamente estar em termos **NOMINAIS**.
> * **NÃO** insira WACC/Ke Real no JSON. Use `valuation_cli.py wacc` para obter `rf_nominal`, `ke` e `wacc` nominais via Fisher.
> * **NÃO** use `cresc_perp = 0` argumentando "crescimento real nulo". Em modelagem nominal, se a empresa repassa tarifas e não tem ganho de volume, `cresc_perp` deve ser **exatamente a Inflação Projetada** (ex: `3.5` ou `4.0`). O teto estrutural (Hard Cap) da arquitetura limita `cresc_perp` em `max(4.5, ipca + 1.0)` no DCF e `4.5%` em Financials/Saúde.

---

### Fase 4: Pré-Validação Cega (`validate`), Execução (`run`), Sanity Checks & Modo Cego

> [!IMPORTANT]
> **O MODO CEGO É OBRIGATÓRIO (BLIND VALUATION):**
> * O agente **NUNCA DEVE CITAR NEM CALCULAR EM TEXTO NO CHAT** o Preço Justo, Preço Teto, Cotação Atual, P/VP justo, P/L justo, Dividend Yield a preço justo, Tetos de Bazin, **NEM o Enterprise Value (EV), Equity Value ou NAV consolidado**.
> * Todos os preços e valores patrimoniais ficam guardados **exclusivamente dentro do arquivo JSON** gerado em `valuations/<TICKER>_valuation.json`.
> * No chat, apresente **apenas o Dossiê das Premissas Econômicas** (retornado por `validate` e `run`) para análise e questionamento do usuário.

#### 🛡️ Subfase 4.1: Pré-Validação Obrigatória (`validate`) e Teste de Sanidade Econômica
1. Monte o arquivo `spec.json` (ou envie via `--stdin`) seguindo o schema de `valuation_cli.py schema <modelo>`.
2. Execute **primeiro** a pré-validação cega (`validate`) — ela audita recência (`audit`), normalização, guardrails e triângulo de crescimento **sem calcular nenhum preço, EV, Equity ou NAV**:
   ```bash
   .venv/bin/python valuation_cli.py validate --stdin < spec.json
   ```
3. Depois execute o motor completo (`run`):
   ```bash
   .venv/bin/python valuation_cli.py run --stdin [--out valuations/<TICKER>_valuation.json] < spec.json
   ```
4. **Verifique a saída do terminal:** Se o motor emitir `• ⚠ ALERTA METODOLÓGICO:` (como o **Spread de Desconto Dinâmico $(K_e - g)$** acima de $\max(10,50\%, R_{f,\text{nom}} + 6,00\% - g_{\text{perp}})$ ou alerta de coerência/base), interrompa a finalização, revise suas premissas e corrija eventual distorção antes de apresentar o dossiê ao usuário.

#### Templates JSON Canônicos por Modelo (Consulte sempre `valuation_cli.py schema <modelo>` para lista completa de campos)

**1. `dcf_fcff` (Concessões, Utilities, Telecom e Indústria):**
```json
{
  "modelo": "dcf_fcff",
  "ticker": "SAPR4",
  "ntnb": 6.5,
  "fcff_componentes": {
    "fco": 1800.0,
    "juros_pagos": 220.0,
    "capex_projetado": 950.0,
    "juros_pagos_no_fco": true,
    "aliquota_ir_csll": 34.0
  },
  "taxas_crescimento": [6.5, 5.5, 4.5, 4.0, 3.5],
  "wacc": 11.45,
  "alavancagem_otima_pct": 35.0,
  "cresc_perp": 3.5,
  "divida": {
    "divida_financeira_liquida": 4200.0,
    "passivos_contingentes": 350.0,
    "pct_contingencia_dedutivel": 80.0,
    "passivos_regulatorios": 0.0,
    "outros_passivos": 0.0,
    "aliquota_ir_csll": 34.0
  },
  "concessao": {
    "prazo_concessao_anos": 22,
    "rab_indenizavel_mi": 10500.0
  },
  "num_acoes": 1511.2,
  "margem_seguranca": 20.0,
  "dpa_projetado": 0.45,
  "pct_jcp": 40.0,
  "growth_context": {
    "historico_fcf": [550.0, 620.0, 710.0],
    "market_share_dinamica": "monopolio_regulado",
    "decomposicao_g1": [3.5, 2.0, 1.0],
    "analise_competitiva": "Concessão regulada com reajuste inflacionário e expansão de RAB."
  },
  "audit": {
    "ano_base": 2025,
    "trimestre_itr": 3,
    "fonte_evidencia": "CVM DFP 2025 + ITR 3T25",
    "empresa": "Sanepar",
    "setor": "Saneamento",
    "justificativa": "Concessão regulada com RAB indenizável e contingências CPC 25 auditadas."
  }
}
```
*(Notas para casos especiais em `dcf_fcff`: (a) Para Telecom, inclua `"telecom": {"ifrs16_expurgado": true, "capex_minimo_historico": 4200.0, "capex_projetado": 4000.0, "normalizar_capex_fluxo": true, "teto_crescimento_oligopolio": 6.0}`, garantindo que `fcff_componentes.fco` já esteja deduzido de principal e juros de lease; (b) Para projetos em Curva "J" com fluxos iniciais negativos, substitua `fcff_componentes`/`fclf_inicial` e `taxas_crescimento` por `"fluxos_explicitos": [-500.0, -200.0, 300.0, 800.0, 1200.0]`; (c) Para empresas industriais sem concessão finita, omita `concessao` e `alavancagem_otima_pct` ou defina como `null`).*

**2. `gordon_ddm` (Bancos e Seguradoras):**
```json
{
  "modelo": "gordon_ddm",
  "ticker": "ITUB4",
  "tipo": "banco",
  "ntnb": 6.5,
  "vpa": 21.5,
  "roe": 21.0,
  "ke": 14.35,
  "cresc_perp": 3.5,
  "payout": 55.0,
  "taxas_crescimento_dpa": [9.0, 7.5, 6.0, 4.5, 3.5],
  "alinhar_dpa_base_ano1": true,
  "num_acoes": 9800.0,
  "margem_seguranca": 20.0,
  "pct_jcp": 30.0,
  "modo_penalizacao": "gradual",
  "roe_10a": 20.5,
  "pdd_atual": 210.0,
  "pdd_media_5a": 205.0,
  "audit": {
    "ano_base": 2025,
    "trimestre_itr": 3,
    "fonte_evidencia": "CVM DFP 2025 + ITR 3T25",
    "empresa": "Itaú Unibanco",
    "setor": "Bancos",
    "justificativa": "DDM multiestágio Clean Surplus calibrado para retenção orgânica."
  }
}
```
*(Para Seguradoras, defina `"tipo": "seguradora"` e utilize `"sinistralidade_atual"`, `"sinistralidade_media_5a"` e `"prazo_acordo_anos"` em vez dos campos de PDD. Lembre: `taxas_crescimento_dpa` é OBRIGATÓRIO sempre que $g_{\text{org}} = \text{ROE} \times (1 - \text{Payout}) > g_{\text{perp}} + 2,0\text{ p.p.}$).*

**3. `sotp_holding` (Holdings com `valuation_ref` em Modo Cego):**
```json
{
  "modelo": "sotp_holding",
  "ticker": "ITSA4",
  "ntnb": 6.5,
  "participacoes": [
    {
      "nome": "Itaú Unibanco",
      "ticker": "ITUB4",
      "quantidade_acoes": 3650.0,
      "preco_mercado": 34.5,
      "valuation_ref": {
        "valuation_json_path": "valuations/ITUB4_valuation.json"
      },
      "dpa_esperado": 2.40
    }
  ],
  "divida_liquida_holding": 3100.0,
  "num_acoes_holding": 10300.0,
  "desconto_holding_pct": 20.0,
  "despesas_adm_holding": 140.0,
  "ke_holding": 14.35,
  "aliquota_ir_holding_pct": 0.0,
  "deduzir_despesas_do_desconto": true,
  "margem_seguranca": 20.0,
  "pct_jcp": 50.0,
  "audit": {
    "ano_base": 2025,
    "trimestre_itr": 3,
    "fonte_evidencia": "CVM DFP 2025 + ITR 3T25 (Controladora Individual)",
    "empresa": "Itaúsa",
    "setor": "Holdings",
    "justificativa": "SOTP intrínseco via valuation_ref preservando Modo Cego."
  }
}
```
*(Nota Anti-Vazamento: Use sempre `"valuation_ref": {"valuation_json_path": "valuations/<TICKER_INVESTIDA>_valuation.json"}` para que o próprio motor Python carregue internamente o `preco_justo` da investida sem que o agente precise ler o arquivo JSON).*

**4. `saude_ans` (Operadoras de Saúde ANS):**
```json
{
  "modelo": "saude_ans",
  "ticker": "ODPV3",
  "ntnb": 6.5,
  "receita_liquida": 2200.0,
  "sinistralidade_mlr_pct": 68.5,
  "despesas_adm_comerciais_pct": 12.0,
  "ganhos_float": 45.0,
  "despesas_juros_fixa": 5.0,
  "aliquota_ir_csll_pct": 34.0,
  "exigencia_capital_ans_pct": 10.0,
  "payout_sustentavel_pct": 85.0,
  "ke": 13.5,
  "cresc_perp": 3.5,
  "taxas_crescimento_receita": [7.0, 6.0, 5.0, 4.0, 3.5],
  "reinvestir_retencao_voluntaria_no_float": true,
  "num_acoes": 550.0,
  "divida_liquida": 0.0,
  "margem_seguranca": 20.0,
  "pct_jcp": 20.0,
  "audit": {
    "ano_base": 2025,
    "trimestre_itr": 3,
    "fonte_evidencia": "CVM DFP 2025 + ITR 3T25",
    "empresa": "Odontoprev",
    "setor": "Saúde Suplementar",
    "justificativa": "DDM Regulatório ANS RN 569/2022 com segregação de float e juros."
  }
}
```

---

### Apresentação no Chat: Dossiê das Premissas
Após executar `validate` e `run`, apresente o Dossiê das Premissas no chat (sem citar preços, EV, Equity Value, NAV ou Tetos de Bazin):
1. **Memória de Fluxos / Resultados:** Detalhe a origem dos dados contábeis (DFP/ITR) e histórico dos últimos 3 anos.
2. **Validação do Triângulo de Crescimento:** Apresente o CAGR histórico, a dinâmica de market share e a decomposição de $g_1$.
3. **Taxa de Desconto ($WACC$ ou $K_e$):** Abra todos os componentes macroeconômicos ($R_f$, inflação, beta, ERP, spread estatal).
4. **Estrutura Patrimonial:** Dívida financeira líquida, quase-dívidas regulatórias/contingentes/atuariais e número de ações.
5. **Métrica Previdenciária de Bazin:** DPA projetado adotado e confirmação de integração dos Tetos de 6% e 8% líquidos (após IRRF sobre JCP) no JSON.
6. **Caminho do Arquivo:** Informe o caminho `valuations/<TICKER>_valuation.json` pronto para ser importado na Calculadora Web.
7. **Matriz de Elegibilidade Previdenciária (Compatível com o Modo Cego):** Classifique qualitativamente o papel da empresa na carteira sem violar o Modo Cego:
   * **Perfil A — Renda Passiva Imediata (*Cash Cows*):** Empresas maduras com alto *payout* atual ($\ge 50\%$) e baixa necessidade de CapEx incremental (ex: Transmissoras maduras, Seguradoras, Grandes Bancos). A atratividade para renda imediata é governada pelos Tetos de Bazin (6% e 8% líquidos) salvos no JSON.
   * **Perfil B — *Compounders* de Infraestrutura / Expansão de RAB:** Concessionárias ou indústrias em ciclo intenso de CapEx com *payout* temporariamente reduzido no Ano 1, mas com $\text{ROIC Marginal} > \text{WACC}$ e forte desalavancagem/expansão de FCFF projetada até o Ano 5. Avalie a elegibilidade pelo potencial de crescimento composto do FCFF e pelo *Yield-on-Cost* projetado na maturação do ciclo ($\text{YoC}_{\text{Ano 5}}$), sem descartar o ativo por baixo dividendo no Ano 1.

---

### 🛡️ Regras de Conduta para Interações e Dúvidas Pós-Valuation:
1. **Preservação Contínua do Modo Cego:** Se o usuário fizer perguntas sobre como o cálculo foi feito ou solicitar a memória matemática, explique as fórmulas e os percentuais, mas **nunca revele o Equity Value, o NAV Bruto/Líquido ou o Preço por Ação no chat**. Instrua o usuário a conferir os valores finais na interface web ou abrindo o arquivo JSON.
2. **Compromisso de Veracidade e Anti-Confabulação:** Quando questionado se determinada análise (como *market share*, dados de concorrentes ou relatórios trimestrais) foi considerada, reporte estritamente o que foi consultado e modelado nos fatos. Nunca afirme ter conduzido análises que não foram efetivamente realizadas nas etapas de coleta.
3. **Vedação de Leitura Pós-Escrita (Anti-Loophole):** O arquivo gerado em `valuations/` é WRITE-ONLY para o agente. É ESTRITAMENTE PROIBIDO usar ferramentas (`read_file`, `cat`, `grep`) para ler o JSON e descobrir o Preço Justo/Teto antes ou durante as interações com o usuário. Para SOTP de Holdings, utilize exclusivamente `valuation_ref.valuation_json_path`.
4. **Bloqueio de Engenharia Reversa em Premissas:** A decomposição do crescimento $g_1$ e demais premissas macroeconômicas deve ser baseada **exclusivamente** na coleta de dados (IPCA projetado, PIB, relatórios setoriais), e NUNCA através de subtração reversa de uma meta ancorada. É vedada a 'confabulação matemática'.
5. **Governança Front-Back (Single Source of Truth):** O Motor Python (`valuation_engine/`) é a ÚNICA fonte da verdade matemática. A Calculadora Web consome exclusivamente o `ValuationResult` produzido em Python.
