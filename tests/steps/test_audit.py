"""Testes unitários para o passo de auditoria e trava de recência contábil."""

import datetime

import pytest

from valuation_engine.schemas.common import AuditMetadata
from valuation_engine.steps.audit import validate_recency


class TestValidateRecency:
    def test_valid_current_and_previous_year(self):
        audit_curr = AuditMetadata(ano_base=2026, trimestre_itr=2, empresa="Sanepar")
        audit_prev = AuditMetadata(ano_base=2025, trimestre_itr=3, empresa="Sanepar")

        assert validate_recency(audit_curr, reference_year=2026) == audit_curr
        assert validate_recency(audit_prev, reference_year=2026) == audit_prev

    def test_missing_audit_raises_value_error(self):
        with pytest.raises(ValueError, match="TRAVA DE SEGURANÇA"):
            validate_recency(None, reference_year=2026)

    def test_stale_ano_base_raises_value_error(self):
        stale = AuditMetadata(ano_base=2024, trimestre_itr=4)
        with pytest.raises(ValueError, match="Dados defasados"):
            validate_recency(stale, reference_year=2026)

    def test_invalid_trimestre_bypassing_pydantic_raises_value_error(self):
        bad_audit = AuditMetadata.model_construct(ano_base=2026, trimestre_itr=5)
        with pytest.raises(ValueError, match="trimestre_itr"):
            validate_recency(bad_audit, reference_year=2026)

    def test_default_reference_year_uses_current_year(self):
        now_year = datetime.datetime.now().year
        audit_ok = AuditMetadata(ano_base=now_year, trimestre_itr=1)
        assert validate_recency(audit_ok) == audit_ok
