from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Category, RecurringTransaction, Transaction, User
from ..schemas import (
    TransactionCreate,
    TransactionUpdate,
    paise_to_rupees,
    rupees_to_paise,
)
from ..services.auth import get_current_user
from ..services.calculations import month_date_bounds
from ..services.recurring import ensure_recurring_for_month

router = APIRouter(prefix="/api", tags=["transactions"])


def _serialize(tx: Transaction, cat_map: dict) -> dict:
    cat = cat_map.get(tx.category_id)
    return {
        "id": tx.id,
        "type": tx.type,
        "amount": paise_to_rupees(tx.amount_paise),
        "amount_paise": tx.amount_paise,
        "category_id": tx.category_id,
        "category_name": cat.name if cat else "Others",
        "category_icon": cat.icon if cat else "MoreHorizontal",
        "category_color": cat.color if cat else "#64748B",
        "description": tx.description,
        "date": tx.date,
        "payment_method": tx.payment_method,
        "is_recurring": tx.is_recurring,
        "recurring_id": tx.recurring_id,
    }


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    cats = db.query(Category).order_by(Category.type.asc(), Category.id.asc()).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "icon": c.icon,
            "color": c.color,
            "type": c.type,
            "is_default": c.is_default,
        }
        for c in cats
    ]


@router.get("/transactions")
def list_transactions(
    year: Optional[int] = Query(None, ge=2000, le=2100),
    month: Optional[int] = Query(None, ge=1, le=12),
    category_id: Optional[int] = None,
    type: Optional[str] = None,
    payment_method: Optional[str] = None,
    search: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    sort_by: str = Query("date", pattern="^(date|amount|category)$"),
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    if year and month:
        ensure_recurring_for_month(db, uid, year, month)

    q = db.query(Transaction).filter(Transaction.user_id == uid)

    if year and month:
        s, e, _ = month_date_bounds(year, month)
        q = q.filter(Transaction.date >= s, Transaction.date <= e)
    if start_date:
        q = q.filter(Transaction.date >= start_date)
    if end_date:
        q = q.filter(Transaction.date <= end_date)
    if category_id:
        q = q.filter(Transaction.category_id == category_id)
    if type in ("expense", "income"):
        q = q.filter(Transaction.type == type)
    if payment_method:
        q = q.filter(Transaction.payment_method == payment_method)
    if search:
        pattern = f"%{search.strip()}%"
        q = q.filter(Transaction.description.ilike(pattern))

    total = q.count()

    if sort_by == "amount":
        order_col = Transaction.amount_paise
    else:
        order_col = Transaction.date

    if sort_dir == "asc":
        q = q.order_by(order_col.asc(), Transaction.id.asc())
    else:
        q = q.order_by(order_col.desc(), Transaction.id.desc())

    rows = q.offset((page - 1) * page_size).limit(page_size).all()
    cat_map = {c.id: c for c in db.query(Category).all()}

    return {
        "items": [_serialize(t, cat_map) for t in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/transactions/frequent")
def frequent_transactions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cat_map = {c.id: c for c in db.query(Category).all()}
    rows = (
        db.query(
            Transaction.description,
            Transaction.category_id,
            Transaction.payment_method,
            func.avg(Transaction.amount_paise).label("avg_paise"),
            func.count(Transaction.id).label("cnt"),
        )
        .filter(Transaction.user_id == current_user.id, Transaction.type == "expense")
        .group_by(Transaction.description, Transaction.category_id, Transaction.payment_method)
        .order_by(func.count(Transaction.id).desc())
        .limit(6)
        .all()
    )
    return [
        {
            "description": r.description,
            "amount": paise_to_rupees(int(r.avg_paise)),
            "category_id": r.category_id,
            "category_name": cat_map[r.category_id].name if r.category_id in cat_map else "Others",
            "category_color": cat_map[r.category_id].color if r.category_id in cat_map else "#64748B",
            "payment_method": r.payment_method,
            "count": r.cnt,
        }
        for r in rows
    ]


@router.post("/transactions", status_code=201)
def create_transaction(
    payload: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.category_id is not None:
        cat = db.query(Category).filter(Category.id == payload.category_id).first()
        if not cat:
            raise HTTPException(status_code=404, detail="Category not found")

    amount_paise = rupees_to_paise(payload.amount)
    recurring_id = None

    if payload.is_recurring:
        day_of_month = int(payload.date.split("-")[2])
        ym = payload.date[:7]
        rec = RecurringTransaction(
            user_id=current_user.id,
            type=payload.type,
            amount_paise=amount_paise,
            category_id=payload.category_id,
            description=payload.description.strip(),
            payment_method=payload.payment_method,
            day_of_month=day_of_month,
            start_date=payload.date,
            last_generated_month=ym,
            is_active=True,
        )
        db.add(rec)
        db.flush()
        recurring_id = rec.id

    tx = Transaction(
        user_id=current_user.id,
        type=payload.type,
        amount_paise=amount_paise,
        category_id=payload.category_id,
        description=payload.description.strip(),
        date=payload.date,
        payment_method=payload.payment_method,
        is_recurring=payload.is_recurring,
        recurring_id=recurring_id,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    cat_map = {c.id: c for c in db.query(Category).all()}
    return _serialize(tx, cat_map)


@router.put("/transactions/{tx_id}")
def update_transaction(
    tx_id: int,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    if payload.type is not None:
        tx.type = payload.type
    if payload.amount is not None:
        tx.amount_paise = rupees_to_paise(payload.amount)
    if payload.category_id is not None:
        cat = db.query(Category).filter(Category.id == payload.category_id).first()
        if not cat:
            raise HTTPException(status_code=404, detail="Category not found")
        tx.category_id = payload.category_id
    if payload.description is not None:
        tx.description = payload.description.strip()
    if payload.date is not None:
        tx.date = payload.date
    if payload.payment_method is not None:
        tx.payment_method = payload.payment_method
    if payload.is_recurring is not None:
        tx.is_recurring = payload.is_recurring

    db.commit()
    db.refresh(tx)
    cat_map = {c.id: c for c in db.query(Category).all()}
    return _serialize(tx, cat_map)


@router.delete("/transactions/{tx_id}")
def delete_transaction(
    tx_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tx = (
        db.query(Transaction)
        .filter(Transaction.id == tx_id, Transaction.user_id == current_user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    cat_map = {c.id: c for c in db.query(Category).all()}
    deleted_data = _serialize(tx, cat_map)
    db.delete(tx)
    db.commit()
    return {"deleted": deleted_data}
