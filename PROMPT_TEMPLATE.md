# Template de Prompt para Valuation (Investidor Defensivo)

Sempre que desejar avaliar uma nova empresa, copie e cole o template abaixo no seu chat. O uso do comando `/boost` ativará a capacidade de investigação profunda necessária para executar a coleta determinística via CVM (`prepare`), fatiar documentos em `reports/` (ou RI oficial) e preencher o contrato JSON validado em Modo Cego (`validate` → `run`) sem alucinações.

---

### O Prompt:

```text
/boost Ative a skill dcf-valuation e conduza o valuation completo da [NOME DA EMPRESA e TICKER].

Diretrizes:
1. Siga estritamente as 4 fases da skill usando o pipeline schema-first da CLI (`prepare` -> `route` -> `schema` -> `wacc` -> `validate` -> `run`). Comece obrigatoriamente por `valuation_cli.py prepare` e `route` para coletar o DFP/ITR mais recente na CVM (complementando com Releases em `reports/` ou RI para métricas gerenciais como EBITDA-AL, RAB, PDD/NPL, Sinistralidade, IFRS 16 e contingências CPC 25).
2. Lembre-se do meu perfil: investidor de 26 anos, estritamente defensivo e focado em acúmulo de patrimônio previdenciário. Aplique as margens de segurança e seja agressivamente cético nas projeções de crescimento terminal e nas premissas.
3. Imprima o bloco "Evidência de Recência" e o resultado da pré-validação cega (`valuation_cli.py validate`) com as premissas macroeconômicas calculadas via `valuation_cli.py wacc` (NTN-B 10a, IPCA, beta setorial, WACC/Ke, crescimento terminal) antes de executar `valuation_cli.py run`, preservando 100% do Modo Cego.
```
