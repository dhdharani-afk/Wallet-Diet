from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def utc_now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(120), nullable=False, default="Dharani")
    email = Column(String(255), nullable=True, unique=True, index=True)
    hashed_password = Column(String(255), nullable=True)
    google_id = Column(String(255), nullable=True, unique=True, index=True)
    profile_picture = Column(String(500), nullable=True)
    auth_provider = Column(String(20), nullable=False, default="email")  # email | google
    avatar = Column(String(50), nullable=False, default="DT")
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
    last_login = Column(DateTime(timezone=True), nullable=True)


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    remember_me = Column(Boolean, nullable=False, default=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(60), nullable=False, unique=True)
    icon = Column(String(50), nullable=False, default="Tag")
    color = Column(String(20), nullable=False, default="#8B5CF6")
    type = Column(String(20), nullable=False, default="expense")  # expense | income | both
    is_default = Column(Boolean, nullable=False, default=True)

    transactions = relationship("Transaction", back_populates="category")
    category_budgets = relationship("CategoryBudget", back_populates="category")


class MonthlyBudget(Base):
    __tablename__ = "monthly_budgets"
    __table_args__ = (UniqueConstraint("user_id", "year", "month", name="uq_budget_user_ym"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    year = Column(Integer, nullable=False, index=True)
    month = Column(Integer, nullable=False, index=True)
    monthly_income_paise = Column(Integer, nullable=False, default=0)
    additional_income_paise = Column(Integer, nullable=False, default=0)
    savings_target_paise = Column(Integer, nullable=False, default=0)
    fixed_expenses_paise = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class CategoryBudget(Base):
    __tablename__ = "category_budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "year", "month", "category_id", name="uq_cat_budget_uymc"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    year = Column(Integer, nullable=False, index=True)
    month = Column(Integer, nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=False)
    limit_paise = Column(Integer, nullable=False, default=0)

    category = relationship("Category", back_populates="category_budgets")


class RecurringTransaction(Base):
    __tablename__ = "recurring_transactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    type = Column(String(20), nullable=False)  # expense | income
    amount_paise = Column(Integer, nullable=False)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    description = Column(String(255), nullable=False)
    payment_method = Column(String(40), nullable=False, default="UPI")
    day_of_month = Column(Integer, nullable=False, default=1)
    start_date = Column(String(10), nullable=False)  # YYYY-MM-DD
    last_generated_month = Column(String(7), nullable=True)  # YYYY-MM
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    type = Column(String(20), nullable=False, index=True)  # expense | income
    amount_paise = Column(Integer, nullable=False)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    description = Column(String(255), nullable=False)
    date = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    payment_method = Column(String(40), nullable=False, default="UPI")
    is_recurring = Column(Boolean, nullable=False, default=False)
    recurring_id = Column(
        Integer, ForeignKey("recurring_transactions.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    category = relationship("Category", back_populates="transactions")


class SavingsGoal(Base):
    __tablename__ = "savings_goals"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String(100), nullable=False)
    icon = Column(String(50), nullable=False, default="Target")
    color = Column(String(20), nullable=False, default="#10B981")
    target_amount_paise = Column(Integer, nullable=False)
    current_amount_paise = Column(Integer, nullable=False, default=0)
    target_date = Column(String(10), nullable=True)  # YYYY-MM-DD
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    contributions = relationship(
        "SavingsContribution",
        back_populates="goal",
        cascade="all, delete-orphan",
        order_by="desc(SavingsContribution.date), desc(SavingsContribution.id)",
    )


class SavingsContribution(Base):
    __tablename__ = "savings_contributions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    goal_id = Column(Integer, ForeignKey("savings_goals.id", ondelete="CASCADE"), nullable=False)
    amount_paise = Column(Integer, nullable=False)
    type = Column(String(20), nullable=False, default="add")  # add | withdraw
    note = Column(String(255), nullable=True)
    date = Column(String(10), nullable=False)  # YYYY-MM-DD
    created_at = Column(DateTime(timezone=True), default=utc_now)

    goal = relationship("SavingsGoal", back_populates="contributions")


class AppSettings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, unique=True, index=True)
    currency = Column(String(10), nullable=False, default="INR")
    theme = Column(String(20), nullable=False, default="dark")
    hide_amounts = Column(Boolean, nullable=False, default=False)
    budget_alerts_enabled = Column(Boolean, nullable=False, default=True)
    alert_threshold_pct = Column(Integer, nullable=False, default=80)
    weekly_summary_enabled = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
