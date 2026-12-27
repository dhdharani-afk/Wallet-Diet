from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Literal
from pydantic import BaseModel, Field, field_validator


def rupees_to_paise(amount: float | int | str | Decimal) -> int:
    d = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(d * 100)


def paise_to_rupees(paise: int) -> float:
    return float((Decimal(paise) / Decimal(100)).quantize(Decimal("0.01")))


class CategoryOut(BaseModel):
    id: int
    name: str
    icon: str
    color: str
    type: str
    is_default: bool

    class Config:
        from_attributes = True


class TransactionCreate(BaseModel):
    type: Literal["expense", "income"]
    amount: float = Field(..., gt=0, description="Amount in rupees")
    category_id: Optional[int] = None
    description: str = Field(..., min_length=1, max_length=255)
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    payment_method: Literal["Cash", "UPI", "Debit Card", "Credit Card", "Bank Transfer"] = "UPI"
    is_recurring: bool = False


class TransactionUpdate(BaseModel):
    type: Optional[Literal["expense", "income"]] = None
    amount: Optional[float] = Field(None, gt=0)
    category_id: Optional[int] = None
    description: Optional[str] = Field(None, min_length=1, max_length=255)
    date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    payment_method: Optional[
        Literal["Cash", "UPI", "Debit Card", "Credit Card", "Bank Transfer"]
    ] = None
    is_recurring: Optional[bool] = None


class TransactionOut(BaseModel):
    id: int
    type: str
    amount: float
    amount_paise: int
    category_id: Optional[int]
    category_name: Optional[str] = None
    category_icon: Optional[str] = None
    category_color: Optional[str] = None
    description: str
    date: str
    payment_method: str
    is_recurring: bool
    recurring_id: Optional[int] = None


class CategoryBudgetInput(BaseModel):
    category_id: int
    limit: float = Field(..., ge=0)


class MonthlyBudgetUpsert(BaseModel):
    year: int = Field(..., ge=2000, le=2100)
    month: int = Field(..., ge=1, le=12)
    monthly_income: float = Field(0, ge=0)
    additional_income: float = Field(0, ge=0)
    savings_target: float = Field(0, ge=0)
    fixed_expenses: float = Field(0, ge=0)
    category_limits: List[CategoryBudgetInput] = []


class SavingsGoalCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    icon: str = "Target"
    color: str = "#10B981"
    target_amount: float = Field(..., gt=0)
    target_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("target_date", mode="before")
    @classmethod
    def empty_date_to_none(cls, v):
        if v == "":
            return None
        return v


class SavingsGoalUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    icon: Optional[str] = None
    color: Optional[str] = None
    target_amount: Optional[float] = Field(None, gt=0)
    target_date: Optional[str] = None


class SavingsContributionCreate(BaseModel):
    amount: float = Field(..., gt=0)
    type: Literal["add", "withdraw"] = "add"
    note: Optional[str] = Field(None, max_length=255)
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")


class SettingsUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    avatar: Optional[str] = Field(None, min_length=1, max_length=50)
    currency: Optional[str] = Field(None, min_length=3, max_length=10)
    theme: Optional[Literal["dark", "light"]] = None
    hide_amounts: Optional[bool] = None
    budget_alerts_enabled: Optional[bool] = None
    alert_threshold_pct: Optional[int] = Field(None, ge=10, le=100)
    weekly_summary_enabled: Optional[bool] = None


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(..., min_length=1, max_length=128)
    remember_me: bool = False


class GoogleAuthRequest(BaseModel):
    credential: str = Field(..., min_length=10)
    remember_me: bool = True


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=120)
    avatar: Optional[str] = Field(None, min_length=1, max_length=50)
