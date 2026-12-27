from calendar import monthrange
from sqlalchemy.orm import Session

from ..models import RecurringTransaction, Transaction


def ensure_recurring_for_month(db: Session, user_id: int, year: int, month: int) -> int:
    """
    Generate any due recurring transactions for (user_id, year, month) without duplicating.
    Returns count of newly generated transactions.
    """
    target_ym = f"{year:04d}-{month:02d}"
    days_in_month = monthrange(year, month)[1]
    month_end = f"{target_ym}-{days_in_month:02d}"

    active_recs = (
        db.query(RecurringTransaction)
        .filter(
            RecurringTransaction.user_id == user_id,
            RecurringTransaction.is_active == True,  # noqa: E712
            RecurringTransaction.start_date <= month_end,
        )
        .all()
    )

    created_count = 0
    for rec in active_recs:
        # Never generate for months before start_date's month
        start_ym = rec.start_date[:7]
        if target_ym < start_ym:
            continue

        # Check if already generated for this month
        existing = (
            db.query(Transaction)
            .filter(
                Transaction.user_id == user_id,
                Transaction.recurring_id == rec.id,
                Transaction.date >= f"{target_ym}-01",
                Transaction.date <= month_end,
            )
            .first()
        )
        if existing:
            continue

        day = min(rec.day_of_month, days_in_month)
        tx_date = f"{target_ym}-{day:02d}"
        tx = Transaction(
            user_id=user_id,
            type=rec.type,
            amount_paise=rec.amount_paise,
            category_id=rec.category_id,
            description=rec.description,
            date=tx_date,
            payment_method=rec.payment_method,
            is_recurring=True,
            recurring_id=rec.id,
        )
        db.add(tx)
        if not rec.last_generated_month or target_ym > rec.last_generated_month:
            rec.last_generated_month = target_ym
        created_count += 1

    if created_count > 0:
        db.commit()
    return created_count
