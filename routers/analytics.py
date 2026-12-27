from calendar import month_abbr
from collections import defaultdict
from datetime import date, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import SavingsContribution, Transaction, User
from ..schemas import paise_to_rupees
from ..services.auth import get_current_user
from ..services.calculations import compute_monthly_summary, month_date_bounds, prev_month
from ..services.insights import generate_insights

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("")
def get_analytics(
    year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    month: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    view: str = Query("monthly", pattern="^(weekly|monthly|yearly)$"),
    category_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    summary = compute_monthly_summary(db, uid, year, month)
    py, pm = prev_month(year, month)
    prev_summary = compute_monthly_summary(db, uid, py, pm)

    start, end, days_in_month = month_date_bounds(year, month)

    daily_trend = []
    if view == "monthly":
        q = db.query(Transaction).filter(
            Transaction.user_id == uid,
            Transaction.date >= start,
            Transaction.date <= end,
            Transaction.type == "expense",
        )
        if category_id:
            q = q.filter(Transaction.category_id == category_id)
        txs = q.all()
        by_day = defaultdict(int)
        for t in txs:
            d = int(t.date.split("-")[2])
            by_day[d] += t.amount_paise
        for d in range(1, days_in_month + 1):
            daily_trend.append({"label": f"{d:02d}", "amount": paise_to_rupees(by_day.get(d, 0))})
    elif view == "weekly":
        today = date.today()
        anchor = today if (year == today.year and month == today.month) else date(year, month, days_in_month)
        week_start = anchor - timedelta(days=6)
        q = db.query(Transaction).filter(
            Transaction.user_id == uid,
            Transaction.date >= week_start.isoformat(),
            Transaction.date <= anchor.isoformat(),
            Transaction.type == "expense",
        )
        if category_id:
            q = q.filter(Transaction.category_id == category_id)
        txs = q.all()
        by_dt = defaultdict(int)
        for t in txs:
            by_dt[t.date] += t.amount_paise
        for i in range(7):
            cur = week_start + timedelta(days=i)
            daily_trend.append(
                {
                    "label": cur.strftime("%a %d"),
                    "amount": paise_to_rupees(by_dt.get(cur.isoformat(), 0)),
                }
            )
    else:
        for m_idx in range(1, 13):
            ms, me, _ = month_date_bounds(year, m_idx)
            q = db.query(Transaction).filter(
                Transaction.user_id == uid,
                Transaction.date >= ms,
                Transaction.date <= me,
                Transaction.type == "expense",
            )
            if category_id:
                q = q.filter(Transaction.category_id == category_id)
            total_p = sum(t.amount_paise for t in q.all())
            daily_trend.append({"label": month_abbr[m_idx], "amount": paise_to_rupees(total_p)})

    months_seq = []
    cy, cm = year, month
    for _ in range(6):
        months_seq.append((cy, cm))
        cy, cm = prev_month(cy, cm)
    months_seq.reverse()

    monthly_comparison = []
    savings_growth = []
    cumulative_saved_p = 0
    for my, mm in months_seq:
        msum = compute_monthly_summary(db, uid, my, mm)
        label = f"{month_abbr[mm]} {str(my)[2:]}"
        monthly_comparison.append(
            {
                "label": label,
                "income": msum["total_income"],
                "expenses": msum["total_expenses"],
                "net": msum["available_balance"],
            }
        )
        ms, me, _ = month_date_bounds(my, mm)
        contribs = (
            db.query(SavingsContribution)
            .filter(
                SavingsContribution.user_id == uid,
                SavingsContribution.date >= ms,
                SavingsContribution.date <= me,
            )
            .all()
        )
        net_contrib_p = sum(
            c.amount_paise if c.type == "add" else -c.amount_paise for c in contribs
        )
        cumulative_saved_p += net_contrib_p
        savings_growth.append(
            {
                "label": label,
                "monthly_savings": paise_to_rupees(net_contrib_p),
                "cumulative_savings": paise_to_rupees(max(0, cumulative_saved_p)),
                "unspent_balance": msum["available_balance"],
            }
        )

    cat_dist = summary["category_breakdown"]
    if category_id:
        cat_dist = [c for c in cat_dist if c["category_id"] == category_id]

    prev_map = {c["name"]: c["spent"] for c in prev_summary["category_breakdown"]}
    category_comparison = [
        {
            "name": c["name"],
            "current": c["spent"],
            "previous": prev_map.get(c["name"], 0.0),
            "color": c["color"],
        }
        for c in summary["category_breakdown"][:8]
    ]

    return {
        "summary": summary,
        "previous_summary": prev_summary,
        "category_distribution": cat_dist,
        "daily_trend": daily_trend,
        "monthly_comparison": monthly_comparison,
        "savings_growth": savings_growth,
        "category_budgets": [c for c in summary["category_breakdown"] if c["limit_paise"] > 0],
        "category_comparison": category_comparison,
        "insights": generate_insights(db, uid, year, month),
    }
