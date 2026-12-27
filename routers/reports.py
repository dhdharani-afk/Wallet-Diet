from calendar import month_abbr
import csv
import io
from datetime import date
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Category, Transaction, User
from ..schemas import paise_to_rupees
from ..services.auth import get_current_user
from ..services.calculations import compute_monthly_summary, month_date_bounds

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/monthly")
def monthly_report(
    year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    month: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    summary = compute_monthly_summary(db, uid, year, month)
    start, end, _ = month_date_bounds(year, month)
    cat_map = {c.id: c for c in db.query(Category).all()}
    txs = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.date >= start,
            Transaction.date <= end,
        )
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .all()
    )
    return {
        "summary": summary,
        "transactions": [
            {
                "id": t.id,
                "date": t.date,
                "description": t.description,
                "category": cat_map[t.category_id].name if t.category_id in cat_map else "Others",
                "type": t.type,
                "payment_method": t.payment_method,
                "amount": paise_to_rupees(t.amount_paise),
            }
            for t in txs
        ],
    }


@router.get("/annual")
def annual_report(
    year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    months = []
    total_income_p = 0
    total_expenses_p = 0
    total_savings_p = 0
    for m in range(1, 13):
        s = compute_monthly_summary(db, uid, year, m)
        months.append(
            {
                "month": m,
                "label": month_abbr[m],
                "income": s["total_income"],
                "expenses": s["total_expenses"],
                "balance": s["available_balance"],
                "savings": s["monthly_savings"],
            }
        )
        total_income_p += s["total_income_paise"]
        total_expenses_p += s["total_expenses_paise"]
        total_savings_p += s["monthly_savings_paise"]

    return {
        "year": year,
        "total_income": paise_to_rupees(total_income_p),
        "total_expenses": paise_to_rupees(total_expenses_p),
        "net_balance": paise_to_rupees(total_income_p - total_expenses_p),
        "total_savings": paise_to_rupees(total_savings_p),
        "months": months,
    }


@router.get("/compare")
def compare_months(
    year1: int = Query(..., ge=2000, le=2100),
    month1: int = Query(..., ge=1, le=12),
    year2: int = Query(..., ge=2000, le=2100),
    month2: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    s1 = compute_monthly_summary(db, uid, year1, month1)
    s2 = compute_monthly_summary(db, uid, year2, month2)

    m1_cats = {c["name"]: c["spent"] for c in s1["category_breakdown"]}
    m2_cats = {c["name"]: c["spent"] for c in s2["category_breakdown"]}
    all_cats = sorted(set(m1_cats.keys()) | set(m2_cats.keys()))

    category_diff = [
        {
            "category": cname,
            "month1": m1_cats.get(cname, 0.0),
            "month2": m2_cats.get(cname, 0.0),
            "diff": round(m2_cats.get(cname, 0.0) - m1_cats.get(cname, 0.0), 2),
        }
        for cname in all_cats
    ]

    return {
        "month1": s1,
        "month2": s2,
        "category_comparison": category_diff,
    }


@router.get("/export/csv")
def export_csv(
    year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    month: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    start, end, _ = month_date_bounds(year, month)
    cat_map = {c.id: c.name for c in db.query(Category).all()}
    txs = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.date >= start,
            Transaction.date <= end,
        )
        .order_by(Transaction.date.asc(), Transaction.id.asc())
        .all()
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Date", "Type", "Category", "Description", "Payment Method", "Amount (INR)", "Recurring"])
    for t in txs:
        writer.writerow(
            [
                t.id,
                t.date,
                t.type,
                cat_map.get(t.category_id, "Others"),
                t.description,
                t.payment_method,
                f"{paise_to_rupees(t.amount_paise):.2f}",
                "Yes" if t.is_recurring else "No",
            ]
        )

    output.seek(0)
    filename = f"spendwise_{year:04d}_{month:02d}_transactions.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
