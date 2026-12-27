from calendar import monthrange
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (
    Category,
    CategoryBudget,
    MonthlyBudget,
    SavingsContribution,
    SavingsGoal,
    Transaction,
)
from ..schemas import paise_to_rupees


def month_date_bounds(year: int, month: int) -> Tuple[str, str, int]:
    days_in_month = monthrange(year, month)[1]
    start = f"{year:04d}-{month:02d}-01"
    end = f"{year:04d}-{month:02d}-{days_in_month:02d}"
    return start, end, days_in_month


def prev_month(year: int, month: int) -> Tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def pct_change(current: int, previous: int) -> Optional[float]:
    if previous <= 0:
        if current > 0:
            return 100.0
        return 0.0
    diff = Decimal(current - previous) / Decimal(previous) * Decimal(100)
    return float(diff.quantize(Decimal("0.1")))


def budget_alert_status(usage_pct: float) -> str:
    if usage_pct >= 100:
        return "exceeded"  # Red
    if usage_pct >= 80:
        return "critical"  # Orange
    if usage_pct >= 60:
        return "warning"  # Yellow
    return "healthy"  # Green


def compute_monthly_summary(db: Session, user_id: int, year: int, month: int) -> Dict:
    start, end, days_in_month = month_date_bounds(year, month)

    budget_row = (
        db.query(MonthlyBudget)
        .filter(
            MonthlyBudget.user_id == user_id,
            MonthlyBudget.year == year,
            MonthlyBudget.month == month,
        )
        .first()
    )

    monthly_income_paise = budget_row.monthly_income_paise if budget_row else 0
    additional_income_paise = budget_row.additional_income_paise if budget_row else 0
    savings_target_paise = budget_row.savings_target_paise if budget_row else 0
    fixed_expenses_paise = budget_row.fixed_expenses_paise if budget_row else 0

    tx_rows = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == user_id,
            Transaction.date >= start,
            Transaction.date <= end,
        )
        .all()
    )

    recorded_income_paise = sum(t.amount_paise for t in tx_rows if t.type == "income")
    total_expenses_paise = sum(t.amount_paise for t in tx_rows if t.type == "expense")

    # Total Income = Salary + Additional Income + Recorded Income transactions
    total_income_paise = monthly_income_paise + additional_income_paise + recorded_income_paise
    available_balance_paise = total_income_paise - total_expenses_paise
    spending_budget_paise = max(0, total_income_paise - savings_target_paise)
    remaining_budget_paise = spending_budget_paise - total_expenses_paise

    if spending_budget_paise > 0:
        budget_usage_pct = float(
            (Decimal(total_expenses_paise) / Decimal(spending_budget_paise) * Decimal(100)).quantize(
                Decimal("0.1")
            )
        )
    else:
        budget_usage_pct = 0.0 if total_expenses_paise == 0 else 100.0

    # Actual savings contributions in this month (net add - withdraw)
    contrib_rows = (
        db.query(SavingsContribution)
        .filter(
            SavingsContribution.user_id == user_id,
            SavingsContribution.date >= start,
            SavingsContribution.date <= end,
        )
        .all()
    )
    monthly_savings_paise = sum(
        c.amount_paise if c.type == "add" else -c.amount_paise for c in contrib_rows
    )
    total_saved_goals_paise = (
        db.query(func.coalesce(func.sum(SavingsGoal.current_amount_paise), 0))
        .filter(SavingsGoal.user_id == user_id)
        .scalar()
        or 0
    )

    if total_income_paise > 0:
        savings_rate_pct = float(
            (
                Decimal(max(0, available_balance_paise))
                / Decimal(total_income_paise)
                * Decimal(100)
            ).quantize(Decimal("0.1"))
        )
    else:
        savings_rate_pct = 0.0

    # Category breakdown
    categories = db.query(Category).all()
    cat_map = {c.id: c for c in categories}
    cat_limits = {
        cb.category_id: cb.limit_paise
        for cb in db.query(CategoryBudget)
        .filter(
            CategoryBudget.user_id == user_id,
            CategoryBudget.year == year,
            CategoryBudget.month == month,
        )
        .all()
    }

    spent_by_cat: Dict[Optional[int], int] = {}
    for t in tx_rows:
        if t.type == "expense":
            spent_by_cat[t.category_id] = spent_by_cat.get(t.category_id, 0) + t.amount_paise

    category_breakdown = []
    for cat_id, cat in cat_map.items():
        if cat.type not in ("expense", "both"):
            continue
        spent_p = spent_by_cat.get(cat_id, 0)
        limit_p = cat_limits.get(cat_id, 0)
        if spent_p == 0 and limit_p == 0:
            continue
        usage = (
            float((Decimal(spent_p) / Decimal(limit_p) * Decimal(100)).quantize(Decimal("0.1")))
            if limit_p > 0
            else 0.0
        )
        category_breakdown.append(
            {
                "category_id": cat_id,
                "name": cat.name,
                "icon": cat.icon,
                "color": cat.color,
                "spent": paise_to_rupees(spent_p),
                "spent_paise": spent_p,
                "limit": paise_to_rupees(limit_p),
                "limit_paise": limit_p,
                "usage_pct": usage,
                "status": budget_alert_status(usage) if limit_p > 0 else "healthy",
                "share_pct": float(
                    (Decimal(spent_p) / Decimal(total_expenses_paise) * Decimal(100)).quantize(
                        Decimal("0.1")
                    )
                )
                if total_expenses_paise > 0
                else 0.0,
            }
        )

    category_breakdown.sort(key=lambda x: x["spent_paise"], reverse=True)

    return {
        "year": year,
        "month": month,
        "days_in_month": days_in_month,
        "monthly_income": paise_to_rupees(monthly_income_paise),
        "additional_income": paise_to_rupees(additional_income_paise),
        "recorded_income": paise_to_rupees(recorded_income_paise),
        "total_income": paise_to_rupees(total_income_paise),
        "total_income_paise": total_income_paise,
        "total_expenses": paise_to_rupees(total_expenses_paise),
        "total_expenses_paise": total_expenses_paise,
        "available_balance": paise_to_rupees(available_balance_paise),
        "available_balance_paise": available_balance_paise,
        "savings_target": paise_to_rupees(savings_target_paise),
        "fixed_expenses": paise_to_rupees(fixed_expenses_paise),
        "spending_budget": paise_to_rupees(spending_budget_paise),
        "spending_budget_paise": spending_budget_paise,
        "remaining_budget": paise_to_rupees(remaining_budget_paise),
        "budget_usage_pct": budget_usage_pct,
        "budget_status": budget_alert_status(budget_usage_pct) if spending_budget_paise > 0 else "healthy",
        "monthly_savings": paise_to_rupees(monthly_savings_paise),
        "monthly_savings_paise": monthly_savings_paise,
        "total_saved_goals": paise_to_rupees(total_saved_goals_paise),
        "total_saved_goals_paise": total_saved_goals_paise,
        "savings_rate_pct": savings_rate_pct,
        "transaction_count": len(tx_rows),
        "category_breakdown": category_breakdown,
    }
