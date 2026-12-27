from datetime import date
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Category, CategoryBudget, MonthlyBudget, User
from ..schemas import MonthlyBudgetUpsert, paise_to_rupees, rupees_to_paise
from ..services.auth import get_current_user
from ..services.calculations import compute_monthly_summary

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


@router.get("")
def get_budget(
    year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
    month: int = Query(default_factory=lambda: date.today().month, ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    summary = compute_monthly_summary(db, uid, year, month)
    expense_categories = (
        db.query(Category)
        .filter(Category.type.in_(["expense", "both"]))
        .order_by(Category.id.asc())
        .all()
    )

    cat_limits = {
        cb.category_id: cb.limit_paise
        for cb in db.query(CategoryBudget)
        .filter(
            CategoryBudget.user_id == uid,
            CategoryBudget.year == year,
            CategoryBudget.month == month,
        )
        .all()
    }
    spent_map = {c["category_id"]: c["spent_paise"] for c in summary["category_breakdown"]}

    categories = []
    for cat in expense_categories:
        limit_p = cat_limits.get(cat.id, 0)
        spent_p = spent_map.get(cat.id, 0)
        usage = round((spent_p / limit_p) * 100, 1) if limit_p > 0 else 0.0
        categories.append(
            {
                "category_id": cat.id,
                "name": cat.name,
                "icon": cat.icon,
                "color": cat.color,
                "limit": paise_to_rupees(limit_p),
                "spent": paise_to_rupees(spent_p),
                "remaining": paise_to_rupees(limit_p - spent_p) if limit_p > 0 else 0.0,
                "usage_pct": usage,
            }
        )

    return {
        "year": year,
        "month": month,
        "monthly_income": summary["monthly_income"],
        "additional_income": summary["additional_income"],
        "recorded_income": summary["recorded_income"],
        "total_income": summary["total_income"],
        "savings_target": summary["savings_target"],
        "fixed_expenses": summary["fixed_expenses"],
        "total_expenses": summary["total_expenses"],
        "available_balance": summary["available_balance"],
        "spending_budget": summary["spending_budget"],
        "remaining_budget": summary["remaining_budget"],
        "budget_usage_pct": summary["budget_usage_pct"],
        "budget_status": summary["budget_status"],
        "categories": categories,
    }


@router.put("")
def upsert_budget(
    payload: MonthlyBudgetUpsert,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    row = (
        db.query(MonthlyBudget)
        .filter(
            MonthlyBudget.user_id == uid,
            MonthlyBudget.year == payload.year,
            MonthlyBudget.month == payload.month,
        )
        .first()
    )
    if not row:
        row = MonthlyBudget(user_id=uid, year=payload.year, month=payload.month)
        db.add(row)

    row.monthly_income_paise = rupees_to_paise(payload.monthly_income)
    row.additional_income_paise = rupees_to_paise(payload.additional_income)
    row.savings_target_paise = rupees_to_paise(payload.savings_target)
    row.fixed_expenses_paise = rupees_to_paise(payload.fixed_expenses)

    for item in payload.category_limits:
        cb = (
            db.query(CategoryBudget)
            .filter(
                CategoryBudget.user_id == uid,
                CategoryBudget.year == payload.year,
                CategoryBudget.month == payload.month,
                CategoryBudget.category_id == item.category_id,
            )
            .first()
        )
        limit_p = rupees_to_paise(item.limit)
        if cb:
            cb.limit_paise = limit_p
        else:
            db.add(
                CategoryBudget(
                    user_id=uid,
                    year=payload.year,
                    month=payload.month,
                    category_id=item.category_id,
                    limit_paise=limit_p,
                )
            )

    db.commit()
    return get_budget(year=payload.year, month=payload.month, db=db, current_user=current_user)
