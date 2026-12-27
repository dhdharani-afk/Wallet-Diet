from datetime import date
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import SavingsContribution, SavingsGoal, User
from ..schemas import (
    SavingsContributionCreate,
    SavingsGoalCreate,
    SavingsGoalUpdate,
    paise_to_rupees,
    rupees_to_paise,
)
from ..services.auth import get_current_user

router = APIRouter(prefix="/api/savings", tags=["savings"])


def _serialize_goal(goal: SavingsGoal) -> dict:
    remaining_p = max(0, goal.target_amount_paise - goal.current_amount_paise)
    pct = (
        float(
            (
                Decimal(goal.current_amount_paise)
                / Decimal(goal.target_amount_paise)
                * Decimal(100)
            ).quantize(Decimal("0.1"))
        )
        if goal.target_amount_paise > 0
        else 0.0
    )

    required_monthly = 0.0
    months_left = None
    if goal.target_date and remaining_p > 0:
        try:
            td = date.fromisoformat(goal.target_date)
            today = date.today()
            diff_months = (td.year - today.year) * 12 + (td.month - today.month)
            months_left = max(1, diff_months)
            required_monthly = paise_to_rupees(remaining_p // months_left)
        except ValueError:
            pass

    return {
        "id": goal.id,
        "name": goal.name,
        "icon": goal.icon,
        "color": goal.color,
        "target_amount": paise_to_rupees(goal.target_amount_paise),
        "current_amount": paise_to_rupees(goal.current_amount_paise),
        "remaining_amount": paise_to_rupees(remaining_p),
        "progress_pct": min(100.0, pct),
        "target_date": goal.target_date,
        "months_left": months_left,
        "required_monthly_contribution": required_monthly,
        "is_completed": goal.current_amount_paise >= goal.target_amount_paise,
        "contributions": [
            {
                "id": c.id,
                "amount": paise_to_rupees(c.amount_paise),
                "type": c.type,
                "note": c.note,
                "date": c.date,
            }
            for c in goal.contributions[:10]
        ],
    }


@router.get("")
def list_goals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goals = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.user_id == current_user.id)
        .order_by(SavingsGoal.id.desc())
        .all()
    )
    total_saved_p = sum(g.current_amount_paise for g in goals)
    total_target_p = sum(g.target_amount_paise for g in goals)
    return {
        "goals": [_serialize_goal(g) for g in goals],
        "total_saved": paise_to_rupees(total_saved_p),
        "total_target": paise_to_rupees(total_target_p),
    }


@router.post("", status_code=201)
def create_goal(
    payload: SavingsGoalCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = SavingsGoal(
        user_id=current_user.id,
        name=payload.name.strip(),
        icon=payload.icon,
        color=payload.color,
        target_amount_paise=rupees_to_paise(payload.target_amount),
        current_amount_paise=0,
        target_date=payload.target_date,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return _serialize_goal(goal)


@router.put("/{goal_id}")
def update_goal(
    goal_id: int,
    payload: SavingsGoalUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.id == goal_id, SavingsGoal.user_id == current_user.id)
        .first()
    )
    if not goal:
        raise HTTPException(status_code=404, detail="Savings goal not found")

    if payload.name is not None:
        goal.name = payload.name.strip()
    if payload.icon is not None:
        goal.icon = payload.icon
    if payload.color is not None:
        goal.color = payload.color
    if payload.target_amount is not None:
        goal.target_amount_paise = rupees_to_paise(payload.target_amount)
    if payload.target_date is not None:
        goal.target_date = payload.target_date or None

    db.commit()
    db.refresh(goal)
    return _serialize_goal(goal)


@router.delete("/{goal_id}")
def delete_goal(
    goal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.id == goal_id, SavingsGoal.user_id == current_user.id)
        .first()
    )
    if not goal:
        raise HTTPException(status_code=404, detail="Savings goal not found")
    db.delete(goal)
    db.commit()
    return {"ok": True}


@router.post("/{goal_id}/contribute")
def contribute_goal(
    goal_id: int,
    payload: SavingsContributionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    goal = (
        db.query(SavingsGoal)
        .filter(SavingsGoal.id == goal_id, SavingsGoal.user_id == current_user.id)
        .first()
    )
    if not goal:
        raise HTTPException(status_code=404, detail="Savings goal not found")

    amt_p = rupees_to_paise(payload.amount)
    if payload.type == "withdraw":
        if amt_p > goal.current_amount_paise:
            raise HTTPException(
                status_code=400, detail="Withdrawal amount exceeds current saved balance"
            )
        goal.current_amount_paise -= amt_p
    else:
        goal.current_amount_paise += amt_p

    contrib = SavingsContribution(
        user_id=current_user.id,
        goal_id=goal.id,
        amount_paise=amt_p,
        type=payload.type,
        note=payload.note.strip() if payload.note else None,
        date=payload.date,
    )
    db.add(contrib)
    db.commit()
    db.refresh(goal)
    return _serialize_goal(goal)
