"""
Dish schemas — dish, ingredients, serving dishes.
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Any
from datetime import datetime

from app.core.enums import KosherType, UnitType
from app.schemas.enum_checks import check_enum_value
from app.schemas.names import RequiredName


# ─── Ingredient ───────────────────────────────────────────────────────

class DishIngredientCreate(BaseModel):
    product_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=255)
    # None = missing in the source recipe (kept as an ingredient, flagged in dish notes)
    quantity: Optional[float] = Field(default=1.0, ge=0)
    unit: Optional[str] = Field(default="יחידות", max_length=50)
    is_serving_component: bool = False
    note: Optional[str] = None

    @field_validator("unit")
    @classmethod
    def _check_unit(cls, value):
        return check_enum_value(value, UnitType, "יחידת מידה")


class DishIngredientUpdate(BaseModel):
    product_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=255)
    quantity: Optional[float] = Field(None, ge=0)
    unit: Optional[str] = Field(None, max_length=50)
    is_serving_component: Optional[bool] = None
    note: Optional[str] = None

    @field_validator("unit")
    @classmethod
    def _check_unit(cls, value):
        return check_enum_value(value, UnitType, "יחידת מידה")


class DishIngredientResponse(BaseModel):
    id: int
    product_id: Optional[int] = None
    name: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = None
    is_serving_component: bool = False
    note: Optional[str] = None
    product: Optional[Any] = None     # ProductResponse when loaded

    model_config = {"from_attributes": True}


# ─── Serving Dish ─────────────────────────────────────────────────────

class ServingDishCreate(BaseModel):
    tool_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=255)
    quantity: int = Field(default=1, ge=1)


class ServingDishUpdate(BaseModel):
    tool_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=255)
    quantity: Optional[int] = Field(None, ge=1)


class ServingDishResponse(BaseModel):
    id: int
    tool_id: Optional[int] = None
    name: Optional[str] = None
    quantity: int
    tool: Optional[Any] = None

    model_config = {"from_attributes": True}


# ─── Dish Menu Mapping Info ───────────────────────────────────────────

class DishMenuMappingInfo(BaseModel):
    """Info about which menu categories a dish is linked to."""
    mapping_id: int
    category_id: int
    category_name_hebrew: str
    menu_type: str
    template_name: str
    sub_meal_name: Optional[str] = None
    is_upgrade: bool = False
    extra_charge: Optional[float] = None
    display_order: int = 0


# ─── Dish ─────────────────────────────────────────────────────────────

def _check_dish_type(value):
    return value or None  # the list itself is in Settings: DishService checks the name


class DishCreate(BaseModel):
    name: RequiredName
    description: Optional[str] = None
    kosher_type: str = Field(default="פרווה")
    base_price: Optional[float] = Field(None, ge=0)
    client_price: Optional[float] = Field(None, ge=0)
    serving_size: Optional[float] = Field(default=1.0, ge=0)  # guests; None = unknown
    yield_quantity: Optional[float] = Field(None, ge=0)
    yield_unit: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None
    serving_description: Optional[str] = None
    waiter_notes: Optional[str] = None
    dish_type: Optional[str] = None
    tray_guests: Optional[str] = Field(None, max_length=30)
    tray_portions: Optional[int] = Field(None, ge=1)
    is_active: bool = True
    ingredients: Optional[List["DishIngredientCreate"]] = []
    serving_dishes: Optional[List["ServingDishCreate"]] = []

    @field_validator("dish_type")
    @classmethod
    def validate_dish_type(cls, value):
        return _check_dish_type(value)


    @field_validator("kosher_type")
    @classmethod
    def _check_kosher(cls, v):
        return check_enum_value(v, KosherType, "כשרות")


class DishUpdate(BaseModel):
    name: Optional[RequiredName] = None
    description: Optional[str] = None
    kosher_type: Optional[str] = None
    base_price: Optional[float] = Field(None, ge=0)
    client_price: Optional[float] = Field(None, ge=0)
    serving_size: Optional[float] = Field(None, ge=0)
    yield_quantity: Optional[float] = Field(None, ge=0)
    yield_unit: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None
    serving_description: Optional[str] = None
    waiter_notes: Optional[str] = None
    dish_type: Optional[str] = None
    tray_guests: Optional[str] = Field(None, max_length=30)
    tray_portions: Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None
    # When sent, replaces the whole recipe. Omit to keep the current ingredients.
    ingredients: Optional[List[DishIngredientCreate]] = None

    @field_validator("dish_type")
    @classmethod
    def validate_dish_type(cls, value):
        return _check_dish_type(value)


    @field_validator("kosher_type")
    @classmethod
    def _check_kosher(cls, v):
        return check_enum_value(v, KosherType, "כשרות")


class DishActiveUpdate(BaseModel):
    is_active: bool


class DishResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    kosher_type: str = "פרווה"
    base_price: Optional[float] = None
    client_price: Optional[float] = None
    serving_size: Optional[float] = None
    yield_quantity: Optional[float] = None
    yield_unit: Optional[str] = None
    notes: Optional[str] = None
    serving_description: Optional[str] = None
    waiter_notes: Optional[str] = None
    dish_type: Optional[str] = None
    tray_guests: Optional[str] = Field(None, max_length=30)
    tray_portions: Optional[int] = Field(None, ge=1)
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    kosher_warning: Optional[str] = None

    ingredients: List[DishIngredientResponse] = []
    serving_dishes: List[ServingDishResponse] = []
    menu_mappings: List[DishMenuMappingInfo] = []

    model_config = {"from_attributes": True}

    @staticmethod
    def from_model(dish, product_map: dict | None = None, tool_map: dict | None = None) -> "DishResponse":
        """Build a full response from an ORM dish with eager-loaded relationships."""
        from app.schemas.product import ProductResponse
        from app.services.kosher_rules import mixed_kosher_warning
        from app.schemas.tool import ToolResponse

        ingredients = []
        for i in dish.ingredients:
            prod = None
            if i.product and i.product_id:
                prod = ProductResponse.from_model(i.product)
            ingredients.append(DishIngredientResponse(
                id=i.id,
                product_id=i.product_id,
                name=i.name,
                quantity=i.quantity,
                unit=(i.unit.value if hasattr(i.unit, "value") else str(i.unit)) if i.unit is not None else None,
                is_serving_component=i.is_serving_component,
                note=i.note,
                product=prod,
            ))

        serving = []
        for s in dish.serving_dishes:
            t = None
            if s.tool and s.tool_id:
                t = ToolResponse.from_model(s.tool)
            serving.append(ServingDishResponse(
                id=s.id,
                tool_id=s.tool_id,
                name=s.name,
                quantity=s.quantity,
                tool=t,
            ))

        # Build menu mappings info
        mappings_info = []
        if hasattr(dish, 'menu_mappings') and dish.menu_mappings:
            for m in dish.menu_mappings:
                if m.is_deleted:
                    continue
                cat = m.category if hasattr(m, 'category') and m.category else None
                if not cat:
                    continue
                # Determine template: category may be linked via sub_meal or directly
                template = None
                sub_meal_name = None
                if hasattr(cat, 'sub_meal') and cat.sub_meal:
                    sub_meal_name = cat.sub_meal.name
                    template = cat.sub_meal.template if hasattr(cat.sub_meal, 'template') else None
                if not template and hasattr(cat, 'template') and cat.template:
                    template = cat.template
                mappings_info.append(DishMenuMappingInfo(
                    mapping_id=m.id,
                    category_id=cat.id,
                    category_name_hebrew=cat.name_hebrew,
                    menu_type=template.menu_type.value if template and hasattr(template.menu_type, 'value') else str(template.menu_type) if template else '',
                    template_name=template.name if template else '',
                    sub_meal_name=sub_meal_name,
                    is_upgrade=m.is_upgrade,
                    extra_charge=m.extra_charge,
                    display_order=m.display_order,
                ))

        return DishResponse(
            id=dish.id,
            name=dish.name,
            description=dish.description,
            kosher_type=dish.kosher_type.value if hasattr(dish.kosher_type, "value") else str(dish.kosher_type),
            base_price=dish.base_price,
            client_price=dish.client_price,
            serving_size=dish.serving_size,
            yield_quantity=dish.yield_quantity,
            yield_unit=dish.yield_unit,
            notes=dish.notes,
            serving_description=dish.serving_description,
            waiter_notes=dish.waiter_notes,
            dish_type=dish.dish_type,
            tray_guests=dish.tray_guests,
            tray_portions=dish.tray_portions,
            is_active=dish.is_active,
            created_at=dish.created_at,
            updated_at=dish.updated_at,
            kosher_warning=mixed_kosher_warning(i.product.kosher_type for i in dish.ingredients if i.product),
            ingredients=ingredients,
            serving_dishes=serving,
            menu_mappings=mappings_info,
        )


class DishListResponse(BaseModel):
    items: List[DishResponse]
    total: int
    skip: int = 0
    limit: int = 50
