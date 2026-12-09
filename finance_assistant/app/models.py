from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

TxType = Literal["income", "expense"]


class Transaction(BaseModel):
    date: date
    description: str = Field(min_length=1, max_length=500)
    amount: Decimal  # always positive; direction is given by `type`
    type: TxType
    category: str = "Uncategorized"
    source: Optional[str] = None

    @field_validator("description")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("description is empty")
        return v

    @field_validator("amount")
    @classmethod
    def _amount(cls, v: Decimal) -> Decimal:
        if not v.is_finite():
            raise ValueError("amount must be finite")
        if v <= 0:
            raise ValueError("amount must be positive")
        return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def signed_amount(self) -> Decimal:
        return self.amount if self.type == "income" else -self.amount
