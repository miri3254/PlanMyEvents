"""Schemas for event calculation settings, results, and serving sets."""

from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.schemas.names import RequiredName


class ExtraProduct(BaseModel):
    """A stock product added to one event by hand (user 2026-12-27)."""
    product_id: Optional[int] = None
    name: RequiredName
    quantity: float = Field(ge=0, le=1_000_000)
    unit: str = Field("יחידות", max_length=30)
    notes: Optional[str] = Field(None, max_length=300)


class TableSettingItemIn(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    tool_id: Optional[int] = Field(None, gt=0)
    quantity: float = Field(1, ge=0, le=1000)
    quantity_basis: Literal["place_setting", "serving_group"] = "place_setting"


class EventTableSetting(BaseModel):
    """The table setting of one event: another set, or rows of its own. It fits one kind of dishware only."""
    group: Literal["disposable", "real", "tray"]
    kind_id: Optional[int] = Field(None, gt=0)
    items: Optional[list[TableSettingItemIn]] = Field(None, max_length=100)


class EventCalculationSettingsBase(BaseModel):
    drinks_enabled: bool = True
    drink_types: Optional[dict[str, bool]] = None
    orange_flavored_mode: str = Field(default="both", pattern="^(orange|flavored|both)$")
    rolls_enabled: bool = True
    roll_splits: Optional[list[dict[str, Any]]] = None
    table_shape: str = Field(default="rectangle", pattern="^(square|round|rectangle)$")
    tablecloth_tool_id: Optional[int] = None
    use_rectangular_for_square: bool = False
    table_overrides: Optional[list[dict[str, Any]]] = None
    event_tool_set_items: Optional[list[dict[str, Any]]] = None
    tablecloth_split: Optional[dict[str, Any]] = None  # {"rectangle": n, "square": m, "extra": [{"name", "quantity"}]}
    tray_tablecloths: Optional[int] = Field(None, ge=0, le=1000)  # tray event; null = the Settings default
    desserts_enabled: bool = False
    other_drinks: Optional[list[dict[str, Any]]] = None  # [{"name", "quantity", "notes"}]
    dish_order_quantities: Optional[dict[str, Optional[Annotated[float, Field(ge=0, le=1_000_000)]]]] = None  # {"<dish_id>": quantity}
    table_setting: Optional[EventTableSetting] = None  # null = by the menu
    portions_per_guest: Optional[float] = Field(None, gt=0, le=50)  # sweet table and trays; null = Settings
    full_setting: Optional[bool] = None  # sweet table: a place for every guest, charged per table
    quantity_overrides: Optional[dict[str, Optional[Annotated[float, Field(ge=0, le=1_000_000)]]]] = None  # {"<override_key>": quantity}
    extra_products: Optional[list[ExtraProduct]] = Field(None, max_length=100)
    credit_card_enabled: bool = False
    credit_card_amount: Optional[float] = Field(None, ge=0)
    credit_card_installments: int = Field(1, ge=1, le=36)  # the limit itself is in Settings
    credit_card_rate: Optional[float] = Field(None, ge=0, le=100)
    credit_card_vat_multiplier: float = Field(1.18, ge=1, le=2)
    notes: Optional[str] = None


class EventCalculationSettingsUpdate(EventCalculationSettingsBase):
    @model_validator(mode="after")
    def validate_roll_splits(self):
        if self.roll_splits:
            total = sum(float(row.get("percent") or 0) for row in self.roll_splits)
            if round(total, 4) < 100:
                raise ValueError("סכום האחוזים של סוגי הלחמניות חייב להיות 100 או יותר")
        return self


class EventCalculationSettingsResponse(EventCalculationSettingsBase):
    id: int
    event_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class CalculationRequirement(BaseModel):
    source_type: str
    item_type: str
    name: str
    quantity: float
    unit: str
    formula_label: Optional[str] = None
    raw_quantity: Optional[float] = None
    product_id: Optional[int] = None
    tool_id: Optional[int] = None
    category: Optional[str] = None
    is_reusable: bool = False
    available_in_stock: float = 0
    reserved_quantity: float = 0
    available_after_reservations: float = 0
    shortage: float = 0
    estimated_price: float = 0
    package_quantity: Optional[float] = None
    need_to_buy_quantity: float = 0
    packages_to_buy: int = 0
    override_key: Optional[str] = None  # the row's quantity can be typed in the event under this key
    computed_quantity: Optional[float] = None  # what the calculation gave, when a quantity was typed
    details: Optional[dict[str, Any]] = None


class CalculationCharge(BaseModel):
    source_type: str
    name: str
    amount: float
    formula_label: Optional[str] = None
    details: Optional[dict[str, Any]] = None


class DessertItem(BaseModel):
    """One dessert of the Settings list."""
    id: Optional[int] = None  # empty for a new dessert
    name: RequiredName = Field(max_length=255)
    product_id: Optional[int] = None  # stock product; empty = a product of the same name
    units_per_guest: Optional[float] = Field(None, ge=0, le=100)  # empty = shares the common total
    client_price: float = Field(0, ge=0, le=1_000_000)  # used by the "per_unit" pricing
    is_default: bool = True  # ticked when desserts are added to an event


class DessertSetItem(BaseModel):
    dessert_id: int  # a dessert added in the same save is named by its temporary negative id
    percent: Optional[float] = Field(None, ge=0, le=1000)  # of the guests; empty = an equal part of what is left


class DessertSet(BaseModel):
    """Desserts that go together (user 2026-12-27). An event picks a set; the default one unless changed."""
    id: Optional[int] = None  # empty or negative for a new set
    name: RequiredName = Field(max_length=100)
    is_default: bool = False
    items: list[DessertSetItem] = Field(default_factory=list, max_length=200)


class DessertConfigPayload(BaseModel):
    per_guest: float = Field(1.5, ge=0, le=100)
    pricing_mode: str = Field("included", pattern="^(included|per_guest|per_unit|per_event)$")
    price: float = Field(0, ge=0, le=10_000_000)
    items: list[DessertItem] = Field(default_factory=list, max_length=200)
    sets: Optional[list[DessertSet]] = Field(None, max_length=50)  # left out = one set of the ticked desserts


class DessertConfigResponse(DessertConfigPayload):
    updated_drafts: int = 0  # draft events whose price was recalculated by this save


class DessertPreviewRequest(BaseModel):
    config: DessertConfigPayload
    guests: int = Field(100, ge=0, le=100_000)


class DessertSetPreview(BaseModel):
    set_id: Optional[int] = None
    total: int
    quantities: dict[int, int]


class EventDessertsUpdate(BaseModel):
    enabled: bool
    # A field that is left out keeps what the event chose before; selected_ids null = the desserts of the set.
    set_id: Optional[int] = None  # null = the default set
    selected_ids: Optional[list[int]] = None
    quantities: dict[int, Optional[Annotated[int, Field(ge=0, le=1_000_000)]]] = {}  # typed units; the rest is computed


class EventDessertOption(BaseModel):
    id: int
    name: str
    selected: bool
    quantity: int
    manual: bool
    percent: Optional[float] = None  # by the set; null = an equal part
    client_price: float = 0


class EventDessertSetOption(BaseModel):
    id: int
    name: str


class EventDessertsSummary(BaseModel):
    enabled: bool
    per_guest: float
    set_id: Optional[int] = None  # the set in use; null for an event approved before sets existed
    sets: list[EventDessertSetOption] = []
    pricing_mode: str
    pricing_label: str
    total_quantity: int
    client_charge: float
    charge_formula: str = ""
    options: list[EventDessertOption] = []


class FixedItemRow(BaseModel):
    """Equipment that always goes along (Settings, "פריטים קבועים"), counted for this event."""
    group: str
    name: str
    quantity: float
    unit: str
    formula_label: str = ""
    notes: str = ""


class EventCalculationSummary(BaseModel):
    event_id: int
    event_name: str
    settings: Optional[EventCalculationSettingsResponse] = None
    has_approved_snapshot: bool = False
    waiter_count: int = 0
    table_count: int = 0
    production_cost: Optional[float] = None
    disposable_tools_cost: float = 0  # included in production_cost
    desserts_cost: float = 0  # included in production_cost
    estimated_profit: Optional[float] = None
    revenue: Optional[float] = None
    table_formula_label: Optional[str] = None
    waiter_formula_label: Optional[str] = None
    computed_waiter_count: int = 0  # before a number typed in the event
    menu_row: Optional[dict[str, Any]] = None  # the calculation row of Settings that counts this event: key, name, linked
    computed_table_count: int = 0
    max_installments: int = 3
    fee_percent: float = 0  # of Settings, when the event has no percent of its own
    drink_options: list[dict[str, str]] = []  # [{"key", "name"}] the drinks of Settings
    fixed_items: list[FixedItemRow] = []
    portions_per_guest: Optional[dict[str, Any]] = None  # {"kind", "value", "default", "typed"}; null = a regular menu
    table_setting: Optional[dict[str, Any]] = None  # the set this event uses, and where it comes from
    desserts: Optional[EventDessertsSummary] = None
    product_requirements: list[CalculationRequirement] = []
    tool_requirements: list[CalculationRequirement] = []
    charge_requirements: list[CalculationCharge] = []
    warnings: list[str] = []
    formula_trace: list[dict[str, Any]] = []


class DishServingSetItemBase(BaseModel):
    tool_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=255)
    quantity: float = Field(default=1, ge=0)
    quantity_basis: str = Field(default="dish_unit", pattern="^(auto|event|table|guest|dish_unit|tray|place_setting|serving_group)$")
    is_reusable: Optional[bool] = None


class DishServingSetItemCreate(DishServingSetItemBase):
    pass


class DishServingSetItemResponse(DishServingSetItemBase):
    id: int
    set_id: int

    model_config = {"from_attributes": True}


class DishServingSetCreate(BaseModel):
    name: RequiredName
    set_type: str = Field(default="serving", pattern="^(serving|packaging)$")
    is_default: bool = False
    dishware_type: Optional[str] = Field(None, max_length=50)
    serving_mode: Optional[str] = Field(None, pattern="^(personal|central)$")
    notes: Optional[str] = None
    items: list[DishServingSetItemCreate] = []


class DishServingSetResponse(BaseModel):
    id: int
    dish_id: int
    name: str
    set_type: str
    is_default: bool
    dishware_type: Optional[str] = None
    serving_mode: Optional[str] = None
    notes: Optional[str] = None
    template_id: Optional[int] = None
    template_name: Optional[str] = None
    items: list[DishServingSetItemResponse] = []

    model_config = {"from_attributes": True}


class DishCalculationRuleCreate(BaseModel):
    rule_type: str = Field(..., min_length=1, max_length=80)
    product_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=255)
    params: Optional[dict[str, Any]] = None
    replaces_ingredient_product_id: Optional[int] = None
    is_active: bool = True


class DishCalculationRuleResponse(DishCalculationRuleCreate):
    id: int
    dish_id: int

    model_config = {"from_attributes": True}


class EventDishServingSelectionUpdate(BaseModel):
    event_dish_id: Optional[int] = None
    event_tray_selection_id: Optional[int] = None
    dish_id: int
    set_id: Optional[int] = None
    set_type: str = Field(default="serving", pattern="^(serving|packaging)$")


class EventManualToolRowUpdate(BaseModel):
    tool_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=255)
    quantity: int = Field(default=1, ge=1)
    is_reusable: bool = False
    notes: Optional[str] = None


class EventManualToolRowsRequest(BaseModel):
    rows: list[EventManualToolRowUpdate] = []


class EventDishServingSelectionsRequest(BaseModel):
    selections: list[EventDishServingSelectionUpdate] = []
