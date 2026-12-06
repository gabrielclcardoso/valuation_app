from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from database import Base


class UserDB(Base):
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    username = Column(String, unique=True, index=True, nullable=False)
    senha_hash = Column(String, nullable=False)
    criado_em = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ValuationDB(Base):
    __tablename__ = "valuations"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(
        Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ticker = Column(String, nullable=False, index=True)
    modelo = Column(String, nullable=False)
    preco_atual = Column(Float, nullable=False)
    preco_justo = Column(Float, nullable=False)
    preco_teto = Column(Float, nullable=False)
    margem_seguranca = Column(Float, nullable=False)
    payload_json = Column(Text, nullable=False)
    criado_em = Column(DateTime, default=lambda: datetime.now(timezone.utc))
