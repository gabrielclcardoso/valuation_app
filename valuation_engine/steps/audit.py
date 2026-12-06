"""Passo de auditoria temporal e verificação de recência contábil (Trava Anti-Defasagem)."""

import datetime

from valuation_engine.schemas.common import AuditMetadata


def validate_recency(
    audit: AuditMetadata | None,
    reference_year: int | None = None,
) -> AuditMetadata:
    """Valida a obrigatoriedade e atualidade dos metadados de auditoria (DFP/ITR).

    Regras preservadas da CLI original (`valuation_cli.py`):
    - `audit` é obrigatório (contendo `ano_base` e `trimestre_itr` entre 1 e 4).
    - `ano_atual - audit.ano_base > 1` é rejeitado como dado defasado.
    """
    if audit is None:
        raise ValueError(
            "TRAVA DE SEGURANÇA: É obrigatório informar 'audit' com 'ano_base' e 'trimestre_itr'. "
            "Isso garante que o agente coletou os balanços mais recentes. "
            "Exemplo: ano_base=2025, trimestre_itr=3."
        )

    if audit.trimestre_itr < 1 or audit.trimestre_itr > 4:
        raise ValueError(
            f"TRAVA DE SEGURANÇA: 'trimestre_itr' inválido ({audit.trimestre_itr}). Deve estar entre 1 e 4."
        )

    ano_atual = reference_year if reference_year is not None else datetime.datetime.now().year
    if ano_atual - audit.ano_base > 1:
        raise ValueError(
            f"TRAVA DE SEGURANÇA: Dados defasados! O ano base ({audit.ano_base}) é velho demais "
            f"para o ano atual ({ano_atual}). Vá pesquisar o DFP/ITR mais recente na CVM ou RI da empresa!"
        )

    return audit
