from typing import Any, Dict
from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    Category,
    CategoryBudget,
    MonthlyBudget,
    RecurringTransaction,
    SavingsContribution,
    SavingsGoal,
    Transaction,
    User,
)
from ..schemas import SettingsUpdate
from ..seed import seed_demo_data
from ..services.auth import ensure_user_settings, get_current_user, make_initials

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cfg = ensure_user_settings(db, current_user.id)
    return {
        "name": current_user.full_name,
        "email": current_user.email,
        "profile_picture": current_user.profile_picture,
        "auth_provider": current_user.auth_provider,
        "avatar": current_user.avatar,
        "currency": cfg.currency,
        "theme": cfg.theme,
        "hide_amounts": cfg.hide_amounts,
        "budget_alerts_enabled": cfg.budget_alerts_enabled,
        "alert_threshold_pct": cfg.alert_threshold_pct,
        "weekly_summary_enabled": cfg.weekly_summary_enabled,
    }


@router.put("")
def update_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cfg = ensure_user_settings(db, current_user.id)

    if payload.name is not None:
        current_user.full_name = payload.name.strip()
        if payload.avatar is None:
            current_user.avatar = make_initials(current_user.full_name)
    if payload.avatar is not None:
        current_user.avatar = payload.avatar.strip().upper()[:4]
    if payload.currency is not None:
        cfg.currency = payload.currency
    if payload.theme is not None:
        cfg.theme = payload.theme
    if payload.hide_amounts is not None:
        cfg.hide_amounts = payload.hide_amounts
    if payload.budget_alerts_enabled is not None:
        cfg.budget_alerts_enabled = payload.budget_alerts_enabled
    if payload.alert_threshold_pct is not None:
        cfg.alert_threshold_pct = payload.alert_threshold_pct
    if payload.weekly_summary_enabled is not None:
        cfg.weekly_summary_enabled = payload.weekly_summary_enabled

    db.commit()
    return get_settings(db=db, current_user=current_user)


@router.get("/backup")
def export_backup(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    cfg = ensure_user_settings(db, uid)
    return {
        "version": 2,
        "user": {"name": current_user.full_name, "avatar": current_user.avatar},
        "settings": {
            "currency": cfg.currency,
            "theme": cfg.theme,
            "hide_amounts": cfg.hide_amounts,
            "budget_alerts_enabled": cfg.budget_alerts_enabled,
            "alert_threshold_pct": cfg.alert_threshold_pct,
            "weekly_summary_enabled": cfg.weekly_summary_enabled,
        },
        "categories": [
            {
                "id": c.id,
                "name": c.name,
                "icon": c.icon,
                "color": c.color,
                "type": c.type,
                "is_default": c.is_default,
            }
            for c in db.query(Category).all()
        ],
        "monthly_budgets": [
            {
                "year": b.year,
                "month": b.month,
                "monthly_income_paise": b.monthly_income_paise,
                "additional_income_paise": b.additional_income_paise,
                "savings_target_paise": b.savings_target_paise,
                "fixed_expenses_paise": b.fixed_expenses_paise,
            }
            for b in db.query(MonthlyBudget).filter(MonthlyBudget.user_id == uid).all()
        ],
        "category_budgets": [
            {
                "year": cb.year,
                "month": cb.month,
                "category_id": cb.category_id,
                "limit_paise": cb.limit_paise,
            }
            for cb in db.query(CategoryBudget).filter(CategoryBudget.user_id == uid).all()
        ],
        "transactions": [
            {
                "type": t.type,
                "amount_paise": t.amount_paise,
                "category_id": t.category_id,
                "description": t.description,
                "date": t.date,
                "payment_method": t.payment_method,
                "is_recurring": t.is_recurring,
            }
            for t in db.query(Transaction).filter(Transaction.user_id == uid).all()
        ],
        "savings_goals": [
            {
                "name": g.name,
                "icon": g.icon,
                "color": g.color,
                "target_amount_paise": g.target_amount_paise,
                "current_amount_paise": g.current_amount_paise,
                "target_date": g.target_date,
                "contributions": [
                    {
                        "amount_paise": c.amount_paise,
                        "type": c.type,
                        "note": c.note,
                        "date": c.date,
                    }
                    for c in g.contributions
                ],
            }
            for g in db.query(SavingsGoal).filter(SavingsGoal.user_id == uid).all()
        ],
    }


@router.post("/restore")
def restore_backup(
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    db.query(SavingsContribution).filter(SavingsContribution.user_id == uid).delete()
    db.query(SavingsGoal).filter(SavingsGoal.user_id == uid).delete()
    db.query(Transaction).filter(Transaction.user_id == uid).delete()
    db.query(RecurringTransaction).filter(RecurringTransaction.user_id == uid).delete()
    db.query(CategoryBudget).filter(CategoryBudget.user_id == uid).delete()
    db.query(MonthlyBudget).filter(MonthlyBudget.user_id == uid).delete()
    db.commit()

    if "settings" in payload:
        cfg = ensure_user_settings(db, uid)
        s = payload["settings"]
        cfg.currency = s.get("currency", cfg.currency)
        cfg.theme = s.get("theme", cfg.theme)
        cfg.hide_amounts = s.get("hide_amounts", cfg.hide_amounts)
        cfg.budget_alerts_enabled = s.get("budget_alerts_enabled", cfg.budget_alerts_enabled)
        cfg.alert_threshold_pct = s.get("alert_threshold_pct", cfg.alert_threshold_pct)
        cfg.weekly_summary_enabled = s.get("weekly_summary_enabled", cfg.weekly_summary_enabled)

    for b in payload.get("monthly_budgets", []):
        b.pop("user_id", None)
        db.add(MonthlyBudget(user_id=uid, **b))

    for cb in payload.get("category_budgets", []):
        cb.pop("user_id", None)
        db.add(CategoryBudget(user_id=uid, **cb))

    for t in payload.get("transactions", []):
        t.pop("user_id", None)
        db.add(Transaction(user_id=uid, **t))

    for g in payload.get("savings_goals", []):
        contribs = g.pop("contributions", [])
        g.pop("user_id", None)
        goal = SavingsGoal(user_id=uid, **g)
        db.add(goal)
        db.flush()
        for c in contribs:
            c.pop("user_id", None)
            db.add(SavingsContribution(user_id=uid, goal_id=goal.id, **c))

    db.commit()
    return {"ok": True, "message": "Backup restored successfully"}


@router.post("/reset")
def reset_all_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    db.query(SavingsContribution).filter(SavingsContribution.user_id == uid).delete()
    db.query(SavingsGoal).filter(SavingsGoal.user_id == uid).delete()
    db.query(Transaction).filter(Transaction.user_id == uid).delete()
    db.query(RecurringTransaction).filter(RecurringTransaction.user_id == uid).delete()
    db.query(CategoryBudget).filter(CategoryBudget.user_id == uid).delete()
    db.query(MonthlyBudget).filter(MonthlyBudget.user_id == uid).delete()
    db.commit()
    return {"ok": True, "message": "Your financial data has been reset"}


@router.post("/seed-demo")
def trigger_demo_seed(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    seed_demo_data(db, current_user.id)
    return {"ok": True, "message": "Demo data loaded successfully"}
