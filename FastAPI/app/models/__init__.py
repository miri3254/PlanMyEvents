"""
Central model registry — import everything so Base.metadata knows all tables.
"""

from app.models.product import Product          # noqa: F401
from app.models.tool import Tool                # noqa: F401
from app.models.dish import (                   # noqa: F401
    Dish,
    DishIngredient,
    ServingDish,
)
from app.models.menu import (                   # noqa: F401
    MenuTemplate,
    MenuSubMeal,
    MenuCategory,
    DishMenuMapping,
)
from app.models.event import (                  # noqa: F401
    DeliveryNoteTemplate,
    Event,
    EventBox,
    EventDeliveryNote,
    EventOwner,
    EventDish,
    EventTraySelection,
)
from app.models.calculation import (            # noqa: F401
    DishCalculationRule,
    DishServingSet,
    DishServingSetItem,
    DishTypeServingTemplate,
    ServingTemplate,
    ServingTemplateItem,
    EventCalculationSettings,
    EventCalculationSnapshot,
    EventDishServingSelection,
    EventManualToolRow,
    ToolReservation,
)
from app.models.audit import AuditLog           # noqa: F401
from app.models.unit_conversion import UnitConversion  # noqa: F401
from app.models.lookup import LookupData               # noqa: F401
from app.models.document_text import DocumentText      # noqa: F401
from app.models.table_setting import TableSettingKind  # noqa: F401
from app.models.calculation_config import CalculationConfig  # noqa: F401
from app.models.dessert import DessertConfig, EventDessertChoice  # noqa: F401
