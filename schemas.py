# schemas.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from valuation_engine.schemas.common import ModelType
from valuation_engine.schemas.outputs import ValuationResult


class LoginRequest(BaseModel):
    username: str
    senha: str
    remember_me: bool = False


class ValuationSaveRequest(BaseModel):
    ticker: str
    preco_atual: float
    result: ValuationResult

    @field_validator("ticker")
    @classmethod
    def _clean_ticker(cls, v: str) -> str:
        return v.strip().upper()


class ValuationRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticker: str
    modelo: ModelType
    preco_atual: float
    preco_justo: float
    preco_teto: float
    margem_seguranca: float
    result: ValuationResult
    criado_em: datetime
