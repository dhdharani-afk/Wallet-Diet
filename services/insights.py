from datetime import date
from decimal import Decimal
from typing import Dict, List
from sqlalchemy.orm import Session

from ..schemas import paise_to_rupees
from .calculations import compute_monthly_summary, pct_change, prev_month


def format_inr(amount: float) -> str:
    """Format number in Indian numbering system, e.g., ₹1,25,000."""
    neg = amount < 0
    val = abs(round(amount))
    s = str(val)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        formatted = ",".join(reversed(parts)) + "," + last3
    else:
        formatted = s
    return f"{'-' if neg else ''}₹{formatted}"


def generate_insights(db: Session, user_id: int, year: int, month: int) -> Dict:
    current = compute_monthly_summary(db, user_id, year, month)
    py, pm = prev_month(year, month)
    previous = compute_monthly_summary(db, user_id, py, pm)

    today = date.today()
    days_in_month = current["days_in_month"]
    if year == today.year and month == today.month:
        elapsed_days = max(1, today.day)
        remaining_days = max(1, days_in_month - today.day)
    elif (year, month) < (today.year, today.month):
        elapsed_days = days_in_month
        remaining_days = 0
    else:
        elapsed_days = 1
        remaining_days = days_in_month

    total_exp_p = current["total_expenses_paise"]
    total_inc_p = current["total_income_paise"]
    spending_budget_p = current["spending_budget_paise"]

    avg_daily_p = total_exp_p // elapsed_days if elapsed_days > 0 else 0
    projected_exp_p = avg_daily_p * days_in_month if total_exp_p > 0 else 0
    estimated_balance_p = total_inc_p - projected_exp_p

    if remaining_days > 0 and spending_budget_p > 0:
        rem_budget_p = max(0, spending_budget_p - total_exp_p)
        safe_daily_p = rem_budget_p // remaining_days
    else:
        safe_daily_p = 0

    highest_cat = (
        current["category_breakdown"][0]
        if current["category_breakdown"] and current["category_breakdown"][0]["spent_paise"] > 0
        else None
    )

    messages: List[Dict] = []

    if highest_cat:
        messages.append(
            {
                "id": "highest_category",
                "type": "info",
                "icon": "TrendingUp",
                "title": "Top Spending Category",
                "message": (
                    f"Your highest spending category this month is {highest_cat['name']} "
                    f"({format_inr(highest_cat['spent'])}, {highest_cat['share_pct']}% of expenses)."
                ),
            }
        )

    if spending_budget_p > 0:
        usage = current["budget_usage_pct"]
        if usage >= 100:
            messages.append(
                {
                    "id": "budget_exceeded",
                    "type": "danger",
                    "icon": "AlertOctagon",
                    "title": "Budget Exceeded",
                    "message": f"You have used {usage}% of your monthly spending budget.",
                }
            )
        elif usage >= 80:
            messages.append(
                {
                    "id": "budget_warning",
                    "type": "warning",
                    "icon": "AlertTriangle",
                    "title": "Approaching Budget Limit",
                    "message": f"You have used {usage}% of your monthly budget.",
                }
            )
        elif total_exp_p > 0:
            messages.append(
                {
                    "id": "budget_healthy",
                    "type": "success",
                    "icon": "CheckCircle2",
                    "title": "Budget On Track",
                    "message": f"You have used {usage}% of your monthly budget so far.",
                }
            )

    # Category comparison vs previous month
    prev_cat_map = {c["name"]: c["spent_paise"] for c in previous["category_breakdown"]}
    for cat in current["category_breakdown"]:
        prev_spent_p = prev_cat_map.get(cat["name"], 0)
        if prev_spent_p > 0 and cat["spent_paise"] > 0:
            change = pct_change(cat["spent_paise"], prev_spent_p)
            if change is not None and change >= 15:
                messages.append(
                    {
                        "id": f"cat_spike_{cat['name'].lower()}",
                        "type": "warning",
                        "icon": "ArrowUpRight",
                        "title": f"{cat['name']} Increase",
                        "message": f"Your {cat['name'].lower()} expenses increased by {round(change)}% compared to last month.",
                    }
                )
                break

    if remaining_days > 0 and spending_budget_p > 0 and safe_daily_p > 0:
        messages.append(
            {
                "id": "safe_daily",
                "type": "info",
                "icon": "Calendar",
                "title": "Safe Daily Allowance",
                "message": f"You can spend {format_inr(paise_to_rupees(safe_daily_p))} per day for the remaining {remaining_days} days of the month.",
            }
        )

    if (
        total_exp_p > 0
        and spending_budget_p > 0
        and projected_exp_p > spending_budget_p
        and remaining_days > 0
    ):
        messages.append(
            {
                "id": "projected_overspend",
                "type": "warning",
                "icon": "Flame",
                "title": "Spending Pace Alert",
                "message": (
                    f"At your current spending rate ({format_inr(paise_to_rupees(avg_daily_p))}/day), "
                    f"you may exceed your budget (projected {format_inr(paise_to_rupees(projected_exp_p))})."
                ),
            }
        )

    if total_inc_p > 0 and current["savings_rate_pct"] > 0:
        messages.append(
            {
                "id": "savings_rate",
                "type": "success",
                "icon": "PiggyBank",
                "title": "Savings Rate",
                "message": f"You are currently retaining {current['savings_rate_pct']}% of your total income this month.",
            }
        )

    return {
        "metrics": {
            "average_daily_expenditure": paise_to_rupees(avg_daily_p),
            "safe_daily_allowance": paise_to_rupees(safe_daily_p),
            "projected_month_end_expenses": paise_to_rupees(projected_exp_p),
            "estimated_month_end_balance": paise_to_rupees(estimated_balance_p),
            "highest_spending_category": highest_cat["name"] if highest_cat else None,
            "highest_spending_amount": highest_cat["spent"] if highest_cat else 0.0,
            "savings_percentage": current["savings_rate_pct"],
            "elapsed_days": elapsed_days,
            "remaining_days": remaining_days,
        },
        "messages": messages,
    }
