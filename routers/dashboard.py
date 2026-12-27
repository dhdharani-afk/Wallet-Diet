from collections import defaultdict
from datetime import date
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Category, Transaction, User
from ..schemas import paise_to_rupees
from ..services.auth import get_current_user
from ..services.calculations import (
    compute_monthly_summary,
    month_date_bounds,
    pct_change,
    prev_month,
)
from ..services.insights import generate_insights
from ..services.recurring import ensure_recurring_for_month

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _serialize_tx(tx: Transaction, cat_map: dict) -> dict:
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


@router.get("")
def get_dashboard(
    year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    month: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    ensure_recurring_for_month(db, uid, year, month)

    current = compute_monthly_summary(db, uid, year, month)
    py, pm = prev_month(year, month)
    previous = compute_monthly_summary(db, uid, py, pm)

    start, end, days_in_month = month_date_bounds(year, month)
    tx_rows = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == uid,
            Transaction.date >= start,
            Transaction.date <= end,
        )
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .all()
    )

    cat_map = {c.id: c for c in db.query(Category).all()}

    # Build daily sparkline arrays (only if there are transactions)
    daily_exp = defaultdict(int)
    daily_inc = defaultdict(int)
    for t in tx_rows:
        day_num = int(t.date.split("-")[2])
        if t.type == "expense":
            daily_exp[day_num] += t.amount_paise
        else:
            daily_inc[day_num] += t.amount_paise

    expense_sparkline = []
    income_sparkline = []
    balance_sparkline = []
    if len(tx_rows) >= 2:
        running_exp = 0
        running_inc = current["total_income_paise"] - current["recorded_income"] * 100
        for d in range(1, days_in_month + 1):
            e_p = daily_exp.get(d, 0)
            i_p = daily_inc.get(d, 0)
            running_exp += e_p
            running_inc += i_p
            expense_sparkline.append({"day": d, "value": paise_to_rupees(e_p)})
            income_sparkline.append({"day": d, "value": paise_to_rupees(i_p)})
            balance_sparkline.append(
                {"day": d, "value": paise_to_rupees(int(running_inc) - running_exp)}
            )

    # Budget & category overspending alerts
    alerts = []
    if current["spending_budget_paise"] > 0:
        usage = current["budget_usage_pct"]
        if usage >= 100:
            alerts.append(
                {
                    "level": "red",
                    "title": "Monthly Budget Exceeded",
                    "message": f"You have spent {usage}% of your monthly spending budget.",
                }
            )
        elif usage >= 80:
            alerts.append(
                {
                    "level": "orange",
                    "title": "Budget Warning",
                    "message": f"You have used {usage}% of your monthly spending budget.",
                }
            )
        elif usage >= 60:
            alerts.append(
                {
                    "level": "yellow",
                    "title": "Budget Watch",
                    "message": f"You have used {usage}% of your monthly spending budget.",
                }
            )

    for cat in current["category_breakdown"]:
        if cat["limit_paise"] > 0 and cat["usage_pct"] >= 80:
            alerts.append(
                {
                    "level": "red" if cat["usage_pct"] >= 100 else "orange",
                    "title": f"{cat['name']} {'Overspent' if cat['usage_pct'] >= 100 else 'Near Limit'}",
                    "message": f"{cat['name']} is at {cat['usage_pct']}% of its monthly limit.",
                }
            )

    # Frequent expenses for Quick Add
    freq_rows = (
        db.query(
            Transaction.description,
            Transaction.category_id,
            Transaction.payment_method,
            func.avg(Transaction.amount_paise).label("avg_paise"),
            func.count(Transaction.id).label("cnt"),
        )
        .filter(Transaction.user_id == uid, Transaction.type == "expense")
        .group_by(Transaction.description, Transaction.category_id, Transaction.payment_method)
        .order_by(func.count(Transaction.id).desc())
        .limit(4)
        .all()
    )
    quick_add = []
    for row in freq_rows:
        cat = cat_map.get(row.category_id)
        quick_add.append(
            {
                "description": row.description,
                "amount": paise_to_rupees(int(row.avg_paise)),
                "category_id": row.category_id,
                "category_name": cat.name if cat else "Others",
                "category_color": cat.color if cat else "#64748B",
                "payment_method": row.payment_method,
                "count": row.cnt,
            }
        )

    insights = generate_insights(db, uid, year, month)

    return {
        "summary": current,
        "comparisons": {
            "income_pct": pct_change(current["total_income_paise"], previous["total_income_paise"]),
            "expense_pct": pct_change(
                current["total_expenses_paise"], previous["total_expenses_paise"]
            ),
            "balance_pct": pct_change(
                current["available_balance_paise"], previous["available_balance_paise"]
            ),
            "savings_pct": pct_change(
                current["monthly_savings_paise"], previous["monthly_savings_paise"]
            ),
        },
        "sparklines": {
            "expense": expense_sparkline,
            "income": income_sparkline,
            "balance": balance_sparkline,
        },
        "alerts": alerts,
        "insights": insights,
        "recent_transactions": [_serialize_tx(t, cat_map) for t in tx_rows[:8]],
        "quick_add": quick_add,
    }
