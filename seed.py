from datetime import date
from sqlalchemy.orm import Session

from .models import (
    Category,
    CategoryBudget,
    MonthlyBudget,
    SavingsContribution,
    SavingsGoal,
    Transaction,
)
from .schemas import rupees_to_paise
from .services.calculations import prev_month

DEFAULT_CATEGORIES = [
    # Expense categories
    {"name": "Food", "icon": "Utensils", "color": "#F97316", "type": "expense"},
    {"name": "Rent", "icon": "Home", "color": "#8B5CF6", "type": "expense"},
    {"name": "Transport", "icon": "Car", "color": "#3B82F6", "type": "expense"},
    {"name": "Shopping", "icon": "ShoppingBag", "color": "#EC4899", "type": "expense"},
    {"name": "Entertainment", "icon": "Film", "color": "#A855F7", "type": "expense"},
    {"name": "Healthcare", "icon": "HeartPulse", "color": "#EF4444", "type": "expense"},
    {"name": "Education", "icon": "GraduationCap", "color": "#06B6D4", "type": "expense"},
    {"name": "Bills", "icon": "Receipt", "color": "#0284C7", "type": "expense"},
    {"name": "Electricity", "icon": "Zap", "color": "#EAB308", "type": "expense"},
    {"name": "Internet", "icon": "Wifi", "color": "#6366F1", "type": "expense"},
    {"name": "Subscriptions", "icon": "Repeat", "color": "#14B8A6", "type": "expense"},
    {"name": "Travel", "icon": "Plane", "color": "#0EA5E9", "type": "expense"},
    {"name": "Groceries", "icon": "ShoppingCart", "color": "#10B981", "type": "expense"},
    {"name": "Others", "icon": "MoreHorizontal", "color": "#64748B", "type": "expense"},
    # Income categories
    {"name": "Salary", "icon": "Briefcase", "color": "#10B981", "type": "income"},
    {"name": "Freelance", "icon": "Laptop", "color": "#8B5CF6", "type": "income"},
    {"name": "Investment", "icon": "TrendingUp", "color": "#06B6D4", "type": "income"},
    {"name": "Bonus", "icon": "Gift", "color": "#F59E0B", "type": "income"},
    {"name": "Other Income", "icon": "Wallet", "color": "#3B82F6", "type": "income"},
]


def ensure_defaults(db: Session) -> None:
    existing_cats = {c.name for c in db.query(Category).all()}
    for item in DEFAULT_CATEGORIES:
        if item["name"] not in existing_cats:
            db.add(Category(**item, is_default=True))
    db.commit()


def seed_demo_data(db: Session, user_id: int) -> None:
    """Populate optional demo data strictly for the given user_id."""
    ensure_defaults(db)
    cat_by_name = {c.name: c.id for c in db.query(Category).all()}

    today = date.today()
    cy, cm = today.year, today.month
    py, pm = prev_month(cy, cm)
    ppy, ppm = prev_month(py, pm)

    months = [(ppy, ppm), (py, pm), (cy, cm)]
    for idx, (y, m) in enumerate(months):
        existing_b = (
            db.query(MonthlyBudget)
            .filter(
                MonthlyBudget.user_id == user_id,
                MonthlyBudget.year == y,
                MonthlyBudget.month == m,
            )
            .first()
        )
        if not existing_b:
            db.add(
                MonthlyBudget(
                    user_id=user_id,
                    year=y,
                    month=m,
                    monthly_income_paise=rupees_to_paise(85000),
                    additional_income_paise=rupees_to_paise(12000 if idx == 2 else 8000),
                    savings_target_paise=rupees_to_paise(25000),
                    fixed_expenses_paise=rupees_to_paise(22500),
                )
            )
            limits = {
                "Food": 9000,
                "Rent": 18000,
                "Transport": 4500,
                "Shopping": 7000,
                "Groceries": 6500,
                "Electricity": 2500,
                "Internet": 1200,
                "Entertainment": 3500,
                "Subscriptions": 1500,
            }
            for cname, lim in limits.items():
                if cname in cat_by_name:
                    db.add(
                        CategoryBudget(
                            user_id=user_id,
                            year=y,
                            month=m,
                            category_id=cat_by_name[cname],
                            limit_paise=rupees_to_paise(lim),
                        )
                    )

    if db.query(Transaction).filter(Transaction.user_id == user_id).count() == 0:
        demo_txs = [
            ("expense", 18000, "Rent", "Monthly Apartment Rent", f"{cy:04d}-{cm:02d}-02", "Bank Transfer"),
            ("expense", 1199, "Internet", "Fiber Broadband Plan", f"{cy:04d}-{cm:02d}-03", "UPI"),
            ("expense", 2150, "Electricity", "BESCOM Electricity Bill", f"{cy:04d}-{cm:02d}-05", "UPI"),
            ("expense", 3450, "Groceries", "BigBasket Weekly Groceries", f"{cy:04d}-{cm:02d}-06", "UPI"),
            ("expense", 1450, "Food", "Dinner at Indiranagar", f"{cy:04d}-{cm:02d}-08", "Credit Card"),
            ("expense", 1850, "Transport", "Metro Card & Uber Rides", f"{cy:04d}-{cm:02d}-10", "UPI"),
            ("expense", 5400, "Shopping", "Running Shoes & Apparel", f"{cy:04d}-{cm:02d}-12", "Credit Card"),
            ("expense", 999, "Subscriptions", "Spotify & Cloud Storage", f"{cy:04d}-{cm:02d}-14", "Debit Card"),
            ("expense", 2800, "Food", "Swiggy & Cafe Orders", f"{cy:04d}-{cm:02d}-16", "UPI"),
            ("expense", 2200, "Entertainment", "IMAX Movie & Bowling", f"{cy:04d}-{cm:02d}-18", "Debit Card"),
            ("expense", 2100, "Groceries", "Fresh Produce & Dairy", f"{cy:04d}-{cm:02d}-20", "Cash"),
            ("income", 6500, "Freelance", "UI Design Consultation", f"{cy:04d}-{cm:02d}-15", "Bank Transfer"),
            ("expense", 18000, "Rent", "Monthly Apartment Rent", f"{py:04d}-{pm:02d}-02", "Bank Transfer"),
            ("expense", 1199, "Internet", "Fiber Broadband Plan", f"{py:04d}-{pm:02d}-03", "UPI"),
            ("expense", 1980, "Electricity", "Electricity Bill", f"{py:04d}-{pm:02d}-05", "UPI"),
            ("expense", 5100, "Groceries", "Monthly Groceries", f"{py:04d}-{pm:02d}-07", "UPI"),
            ("expense", 3900, "Food", "Dining Out & Delivery", f"{py:04d}-{pm:02d}-11", "Credit Card"),
            ("expense", 3600, "Shopping", "Headphones & Accessories", f"{py:04d}-{pm:02d}-15", "Credit Card"),
            ("expense", 2900, "Transport", "Fuel & Cabs", f"{py:04d}-{pm:02d}-19", "UPI"),
            ("expense", 1800, "Healthcare", "Dental Checkup", f"{py:04d}-{pm:02d}-22", "Debit Card"),
            ("expense", 18000, "Rent", "Monthly Apartment Rent", f"{ppy:04d}-{ppm:02d}-02", "Bank Transfer"),
            ("expense", 4800, "Groceries", "Supermarket Haul", f"{ppy:04d}-{ppm:02d}-08", "UPI"),
            ("expense", 3200, "Food", "Restaurants & Coffee", f"{ppy:04d}-{ppm:02d}-14", "UPI"),
            ("expense", 4200, "Travel", "Weekend Coorg Trip", f"{ppy:04d}-{ppm:02d}-20", "Credit Card"),
        ]
        for ttype, amt, cname, desc, dt, pmeth in demo_txs:
            db.add(
                Transaction(
                    user_id=user_id,
                    type=ttype,
                    amount_paise=rupees_to_paise(amt),
                    category_id=cat_by_name.get(cname),
                    description=desc,
                    date=dt,
                    payment_method=pmeth,
                    is_recurring=False,
                )
            )

    if db.query(SavingsGoal).filter(SavingsGoal.user_id == user_id).count() == 0:
        goals = [
            ("Emergency Fund", "Shield", "#10B981", 300000, 165000, f"{cy + 1:04d}-06-01"),
            ("New MacBook Pro", "Laptop", "#8B5CF6", 180000, 95000, f"{cy + 1:04d}-03-15"),
            ("Japan Vacation", "Plane", "#06B6D4", 220000, 62000, f"{cy + 1:04d}-11-01"),
        ]
        for name, icon, color, target, current, tdate in goals:
            g = SavingsGoal(
                user_id=user_id,
                name=name,
                icon=icon,
                color=color,
                target_amount_paise=rupees_to_paise(target),
                current_amount_paise=rupees_to_paise(current),
                target_date=tdate,
            )
            db.add(g)
            db.flush()
            db.add(
                SavingsContribution(
                    user_id=user_id,
                    goal_id=g.id,
                    amount_paise=rupees_to_paise(current),
                    type="add",
                    note="Initial savings allocation",
                    date=f"{cy:04d}-{cm:02d}-01",
                )
            )

    db.commit()
