"""Registro determinístico de empresas da B3 e perfis setoriais de risco."""

from valuation_engine.registry.companies import (
    COMPANY_REGISTRY,
    PDF_ALIAS_STOP_WORDS,
    SECTOR_RISK_PROFILES,
    CompanyProfile,
    SectorRiskProfile,
    get_pdf_aliases,
    get_sector_risk_profile,
    lookup_company,
    normalize_ticker_prefix,
)

__all__ = [
    "COMPANY_REGISTRY",
    "PDF_ALIAS_STOP_WORDS",
    "SECTOR_RISK_PROFILES",
    "CompanyProfile",
    "SectorRiskProfile",
    "normalize_ticker_prefix",
    "lookup_company",
    "get_pdf_aliases",
    "get_sector_risk_profile",
]
