# routers/valuations.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import ValuationDB
from schemas import ValuationRecordResponse, ValuationSaveRequest
from security import get_current_user_id
from valuation_engine.schemas.outputs import ValuationResult

router = APIRouter(tags=["Valuations"])


@router.post("/valuations", response_model=ValuationRecordResponse)
def save_valuation(
    req: ValuationSaveRequest,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    row = ValuationDB(
        usuario_id=user_id,
        ticker=req.ticker,
        modelo=req.result.modelo,
        preco_atual=req.preco_atual,
        preco_justo=req.result.preco_justo,
        preco_teto=req.result.preco_teto,
        margem_seguranca=req.result.margem_seguranca,
        payload_json=req.result.model_dump_json(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return ValuationRecordResponse(
        id=row.id,
        ticker=row.ticker,
        modelo=row.modelo,
        preco_atual=row.preco_atual,
        preco_justo=row.preco_justo,
        preco_teto=row.preco_teto,
        margem_seguranca=row.margem_seguranca,
        result=req.result,
        criado_em=row.criado_em,
    )


@router.get("/valuations", response_model=list[ValuationRecordResponse])
def list_valuations(
    db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)
):
    history = (
        db.query(ValuationDB)
        .filter(ValuationDB.usuario_id == user_id)
        .order_by(ValuationDB.id.desc())
        .all()
    )

    return [
        ValuationRecordResponse(
            id=row.id,
            ticker=row.ticker,
            modelo=row.modelo,
            preco_atual=row.preco_atual,
            preco_justo=row.preco_justo,
            preco_teto=row.preco_teto,
            margem_seguranca=row.margem_seguranca,
            result=ValuationResult.model_validate_json(row.payload_json),
            criado_em=row.criado_em,
        )
        for row in history
    ]


@router.delete("/valuations/{valuation_id}")
def delete_valuation(
    valuation_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
):
    valuation = (
        db.query(ValuationDB)
        .filter(ValuationDB.id == valuation_id, ValuationDB.usuario_id == user_id)
        .first()
    )
    if not valuation:
        raise HTTPException(status_code=404, detail="Registo não encontrado.")
    db.delete(valuation)
    db.commit()
    return {"message": "Valuation eliminado."}
