"""
Tool schemas.
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional
from datetime import datetime

from app.core.enums import ToolCategory, ToolSubCategory
from app.schemas.enum_checks import check_enum_value


class ToolCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    brand: Optional[str] = None
    category: str = Field(default="כלי הגשה")
    sub_category: str = Field(default="אמיתי")
    quantity_in_stock: int = Field(default=0, ge=0)
    min_stock_level: int = Field(default=0, ge=0)
    price_per_unit: float = Field(default=0.0, ge=0)
    package_quantity: int = Field(default=1, ge=1)
    package_price: Optional[float] = Field(None, ge=0)
    description: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None

    @field_validator("category")
    @classmethod
    def _check_category(cls, v):
        return check_enum_value(v, ToolCategory, "קטגוריית כלי")

    @field_validator("sub_category")
    @classmethod
    def _check_sub_category(cls, v):
        return check_enum_value(v, ToolSubCategory, "סוג כלי")


class ToolUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    brand: Optional[str] = None
    category: Optional[str] = None
    sub_category: Optional[str] = None
    quantity_in_stock: Optional[int] = Field(None, ge=0)
    min_stock_level: Optional[int] = Field(None, ge=0)
    price_per_unit: Optional[float] = Field(None, ge=0)
    package_quantity: Optional[int] = Field(None, ge=1)
    package_price: Optional[float] = Field(None, ge=0)
    description: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None

    @field_validator("category")
    @classmethod
    def _check_category(cls, v):
        return check_enum_value(v, ToolCategory, "קטגוריית כלי")

    @field_validator("sub_category")
    @classmethod
    def _check_sub_category(cls, v):
        return check_enum_value(v, ToolSubCategory, "סוג כלי")


class ToolResponse(BaseModel):
    id: int
    name: str
    brand: Optional[str] = None
    category: str
    sub_category: str
    quantity_in_stock: int = 0
    min_stock_level: int = 0
    inventory_status: str              # computed
    price_per_unit: float = 0.0
    package_quantity: int = 1
    package_price: Optional[float] = None
    description: Optional[str] = None
    color: Optional[str] = None
    size: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}

    @staticmethod
    def from_model(tool) -> "ToolResponse":
        return ToolResponse(
            id=tool.id,
            name=tool.name,
            brand=tool.brand,
            category=tool.category.value if hasattr(tool.category, "value") else str(tool.category),
            sub_category=tool.sub_category.value if hasattr(tool.sub_category, "value") else str(tool.sub_category),
            quantity_in_stock=tool.quantity_in_stock,
            min_stock_level=tool.min_stock_level,
            inventory_status=tool.inventory_status,
            price_per_unit=tool.price_per_unit,
            package_quantity=tool.package_quantity or 1,
            package_price=tool.package_price,
            description=tool.description,
            color=tool.color,
            size=tool.size,
            created_at=tool.created_at,
            updated_at=tool.updated_at,
        )


class ToolListResponse(BaseModel):
    items: list[ToolResponse]
    total: int
    skip: int = 0
    limit: int = 50


class ToolDeleteRequest(BaseModel):
    ids: list[int] = Field(..., min_length=1)
