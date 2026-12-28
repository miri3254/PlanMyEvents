"""Validation of the calculation numbers edited in Settings (services/calculation_config.py)."""
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.names import RequiredName

Amount = Annotated[float, Field(ge=0, le=1_000_000)]
Positive = Annotated[float, Field(gt=0, le=1_000_000)]
Key = Annotated[str, Field(max_length=60)]
FixedMenu = Literal["regular", "sweet", "shabbat", "tray"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileAmounts(Strict):
    """One number per kind of menu; 0 = not calculated in that kind."""
    regular: Amount
    sweet: Amount
    shabbat: Amount
    shabbat_split: Amount


class TablesConfig(Strict):
    guests_per_table: Positive
    sweet_share: float = Field(gt=0, le=1)


class PortionsConfig(Strict):
    sweet: float = Field(gt=0, le=50)
    tray: float = Field(ge=0, le=50)  # 0 = not calculated


class WaiterGroup(Strict):
    guests: Positive
    disposable: Amount
    real: Amount


class WaitersConfig(Strict):
    regular: WaiterGroup
    shabbat: WaiterGroup


class DrinkItem(Strict):
    key: Key = ""  # empty for a new drink
    name: RequiredName = Field(max_length=100)
    round: Literal["up", "down"] = "up"
    portions_per_bottle: ProfileAmounts
    product_id: Optional[int] = None


class DrinksConfig(Strict):
    items: list[DrinkItem] = Field(max_length=50)
    multipliers: ProfileAmounts


class TableclothsConfig(Strict):
    portions_per_cloth: ProfileAmounts
    multipliers: ProfileAmounts
    spare_per: Amount


class RollsConfig(Strict):
    per_portion: ProfileAmounts


class CrackersConfig(Strict):
    portions_per_pack: ProfileAmounts


class SweetDish(Strict):
    key: Key = ""
    name: RequiredName = Field(max_length=100)
    dish_ids: list[int] = Field(default_factory=list, max_length=500)
    portions_per_unit: Amount


class Garnish(Strict):
    key: Key = ""
    name: RequiredName = Field(max_length=150)
    factor: Amount
    divisor: Positive
    unit: RequiredName = Field(max_length=30)
    group: RequiredName = Field(max_length=100)
    audience_fraction: float = Field(1, ge=0, le=1)
    product_id: Optional[int] = None  # the product that is used up, unless the dish names another one


class MeatKind(Strict):
    """How many portions one unit (kg, half a breast) is enough for."""
    key: Key = ""
    name: RequiredName = Field(max_length=100)
    portions_per_unit: Positive
    unit: RequiredName = Field(max_length=30)


Whole = Literal["up", "nearest", "down"]


class RoundingConfig(Strict):
    rolls: Whole
    tablecloths: Whole
    crackers: Whole
    dishes: Whole
    garnishes: Literal["none", "up", "nearest", "down"]
    waiters: Whole
    meat: Whole


class GeneralConfig(Strict):
    upcoming_days: int = Field(ge=1, le=365)
    trend_months: int = Field(ge=1, le=24)
    backups_kept: int = Field(ge=1, le=365)


Text = Annotated[str, Field(max_length=300)]


class ServingTexts(Strict):
    rolls_vessel: Text
    crackers_vessel: Text
    central_rule: Text


class FeesConfig(Strict):
    percent: float = Field(ge=0, le=100)
    vat_percent: float = Field(ge=0, le=100)
    max_installments: int = Field(ge=1, le=36)


class SettingPrice(Strict):
    price: Amount
    per: Positive = 1


class SettingPricesConfig(Strict):
    tray: SettingPrice
    regular: SettingPrice
    sweet_full_table: Amount


class ShoppingConfig(Strict):
    reserve_percent: float = Field(ge=0, le=500)


class EventsConfig(Strict):
    guest_change_days: int = Field(ge=0, le=365)


class FixedItem(Strict):
    key: Key = ""
    group: Literal["extras", "spare", "waiter_event", "waiter_each"]
    name: RequiredName = Field(max_length=200)
    quantity: Amount
    unit: str = Field("יחידות", max_length=30)
    basis: Literal["event", "table", "waiter", "guest", "beyond_setting"] = "event"
    per: Positive = 1
    menus: list[FixedMenu] = []  # empty = every menu
    menu_ids: list[int] = Field(default_factory=list, max_length=500)  # only these menus; replaces the kinds above
    dish_ids: list[int] = Field(default_factory=list, max_length=2000)  # only when one of these dishes is served
    keywords: str = Field("", max_length=300)  # or when a dish with such a name is served
    kosher: list[str] = Field(default_factory=list, max_length=3)
    product_id: Optional[int] = None  # a stock product, or a tool; never both
    tool_id: Optional[int] = None
    notes: str = Field("", max_length=300)

    @field_validator("unit")
    @classmethod
    def _unit(cls, value: str) -> str:
        return value.strip() or "יחידות"

    @model_validator(mode="after")
    def _one_link(self):
        if self.product_id and self.tool_id:
            raise ValueError(f"'{self.name}': אפשר לקשר למוצר או לכלי, לא לשניהם")
        return self


class CalculationConfigPayload(Strict):
    tables: TablesConfig
    waiters: WaitersConfig
    drinks: DrinksConfig
    tablecloths: TableclothsConfig
    rolls: RollsConfig
    crackers: CrackersConfig
    sweet_dishes: list[SweetDish] = Field(max_length=100)
    garnishes: list[Garnish] = Field(max_length=200)
    meat: list[MeatKind] = Field(max_length=50)
    rounding: RoundingConfig
    fees: FeesConfig
    setting_prices: SettingPricesConfig
    shopping: ShoppingConfig
    events: EventsConfig
    portions: PortionsConfig
    general: GeneralConfig
    serving_texts: ServingTexts
    fixed_items: list[FixedItem] = Field(max_length=200)

    @model_validator(mode="after")
    def _unique_names(self):
        lists = (("משקאות", self.drinks.items), ("מנות של שולחן מתוק", self.sweet_dishes), ("תוספות וסלטים", self.garnishes),
                 ("בשר", self.meat))
        for title, rows in lists:
            names = [row.name for row in rows]
            twice = next((name for name in names if names.count(name) > 1), None)
            if twice:
                raise ValueError(f"'{twice}' מופיע פעמיים ברשימת {title}")
        rows_of: dict[int, str] = {}
        for row in self.sweet_dishes:
            row.dish_ids = list(dict.fromkeys(row.dish_ids))
            for dish_id in row.dish_ids:
                if dish_id in rows_of:
                    raise ValueError(f"אותה מנה נבחרה בשתי שורות של שולחן מתוק: '{rows_of[dish_id]}' ו'{row.name}'")
                rows_of[dish_id] = row.name
        return self

    def with_keys(self) -> dict:
        """Rows added in the screen get a key of their own; it is never reused for another row."""
        payload = self.model_dump()
        for rows in (payload["drinks"]["items"], payload["sweet_dishes"], payload["garnishes"], payload["fixed_items"],
                     payload["meat"]):
            used: set[str] = set()
            number = max((int(row["key"][5:]) for row in rows if row["key"].startswith("added") and row["key"][5:].isdigit()), default=0)
            for row in rows:
                if not row["key"] or row["key"] in used:
                    number += 1
                    row["key"] = f"added{number}"
                used.add(row["key"])
        return payload


class CalculationConfigResponse(BaseModel):
    config: dict
    defaults: dict
    updated_drafts: int = 0
