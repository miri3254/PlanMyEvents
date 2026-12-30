"""
Menu service — CRUD for menu templates, categories, dish mappings, and validation.
"""

from typing import Optional, List

from sqlalchemy.orm import Session

from app.repositories.menu_repo import MenuRepository
from app.models.menu import MenuTemplate, MenuSubMeal, MenuCategory, DishMenuMapping
from app.models.dish import Dish
from app.core.constants import GUEST_COUNT_RULES
from app.services.usage_service import UsageService, ensure_unused
from app.utils.errors import AppException
from app.utils.validation_messages import FIELD_LABELS
from app.services.kosher_rules import allowed_dish_kosher, is_dish_allowed_in_menu, kosher_conflict_message
from app.utils.app_logging import logger
from app.services.calculation_config import CalculationConfigService, menu_row
from app.services.table_setting_service import TableSettingService


def effective_quota(cat: MenuCategory, guest_count: int) -> Optional[int]:
    """Apply guest_count_rules to adjust quota dynamically."""
    base_quota = cat.quota
    if not base_quota:
        return None

    rules = cat.guest_count_rules
    if rules and guest_count:
        threshold = rules.get("threshold")
        bonus = rules.get("bonus_quota", 0)
        if threshold and guest_count > threshold:
            return base_quota + bonus

    return base_quota


class MenuService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = MenuRepository(db)

    # ── Templates ─────────────────────────────────────────────────────

    def get_all_templates(self) -> list[dict]:
        templates = self.repo.get_all_templates()
        return [self._template_response(t) for t in templates]

    def get_template(self, menu_type: str) -> dict:
        t = self.repo.get_template_by_type(menu_type)
        if not t:
            raise AppException(404, "תבנית תפריט לא נמצאה")
        return self._template_response(t)

    def get_template_by_id(self, template_id: int) -> dict:
        t = (
            self.db.query(MenuTemplate)
            .filter(MenuTemplate.id == template_id, MenuTemplate.is_deleted == False)  # noqa: E712
            .first()
        )
        if not t:
            raise AppException(404, "תבנית תפריט לא נמצאה")
        return self._template_response(t)

    def _template_response(self, t: MenuTemplate) -> dict:
        sub_meals = []
        for sm in t.sub_meals:
            categories = []
            for cat in sm.categories:
                mappings = self.repo.get_dishes_for_category(cat.id)
                dishes_data = []
                for m in mappings:
                    dish = self.db.query(Dish).filter(Dish.id == m.dish_id).first()
                    if dish and not dish.is_deleted:
                        dishes_data.append({
                            "id": m.id,
                            "dish_id": m.dish_id,
                            "dish_name": dish.name,
                            "dish_kosher_type": dish.kosher_type.value if hasattr(dish.kosher_type, "value") else str(dish.kosher_type),
                            "default_serving_mode": m.default_serving_mode,
                            "is_upgrade": m.is_upgrade,
                            "extra_charge": m.extra_charge,
                            "units_per_guest": m.units_per_guest,
                            "shares_with_id": m.shares_with_id,
                            "tray_quantity": m.tray_quantity,
                            "tray_price": m.tray_price,
                            "tray_cost": m.tray_cost,
                            "tray_packaging": m.tray_packaging,
                            "base_price": dish.base_price,
                            "dish_client_price": dish.client_price,
                        })
                categories.append({
                    "id": cat.id,
                    "name": cat.name,
                    "name_hebrew": cat.name_hebrew,
                    "display_order": cat.display_order,
                    "quota": cat.quota,
                    "is_required": cat.is_required,
                    "tray_quantity": cat.tray_quantity,
                    "tray_price": cat.tray_price,
                    "tray_cost": cat.tray_cost,
                    "units_per_guest": cat.units_per_guest,
                    "guest_count_rules": cat.guest_count_rules,
                    "dish_mappings": dishes_data,
                })
            sub_meals.append({
                "id": sm.id,
                "name": sm.name,
                "display_order": sm.display_order,
                "is_splittable": sm.is_splittable,
                "split_extra_charge": sm.split_extra_charge,
                "categories": categories,
            })
        
        # Direct categories (not inside a sub-meal)
        direct_categories = []
        for cat in t.categories:
            # Only include categories that don't belong to a sub-meal
            if cat.sub_meal_id is None:
                mappings = self.repo.get_dishes_for_category(cat.id)
                dishes_data = []
                for m in mappings:
                    dish = self.db.query(Dish).filter(Dish.id == m.dish_id).first()
                    if dish and not dish.is_deleted:
                        dishes_data.append({
                            "id": m.id,
                            "dish_id": m.dish_id,
                            "dish_name": dish.name,
                            "dish_kosher_type": dish.kosher_type.value if hasattr(dish.kosher_type, "value") else str(dish.kosher_type),
                            "default_serving_mode": m.default_serving_mode,
                            "is_upgrade": m.is_upgrade,
                            "extra_charge": m.extra_charge,
                            "units_per_guest": m.units_per_guest,
                            "shares_with_id": m.shares_with_id,
                            "tray_quantity": m.tray_quantity,
                            "tray_price": m.tray_price,
                            "tray_cost": m.tray_cost,
                            "tray_packaging": m.tray_packaging,
                            "base_price": dish.base_price,
                            "dish_client_price": dish.client_price,
                        })
                direct_categories.append({
                    "id": cat.id,
                    "name": cat.name,
                    "name_hebrew": cat.name_hebrew,
                    "display_order": cat.display_order,
                    "quota": cat.quota,
                    "quota_description": cat.quota_description,
                    "is_required": cat.is_required,
                    "tray_quantity": cat.tray_quantity,
                    "tray_price": cat.tray_price,
                    "tray_cost": cat.tray_cost,
                    "units_per_guest": cat.units_per_guest,
                    "guest_count_rules": cat.guest_count_rules,
                    "dish_mappings": dishes_data,
                })

        kind = menu_row(self._calculation_config(), t.tablecloth_profile)["kind"]
        return {
            "id": t.id,
            "menu_type": t.menu_type.value if hasattr(t.menu_type, "value") else str(t.menu_type),
            "name": t.name,
            "tablecloth_profile": t.tablecloth_profile,
            "calculation_kind": kind,
            "disposable_setting_id": t.disposable_setting_id,
            "real_setting_id": t.real_setting_id,
            "tray_setting_id": t.tray_setting_id,
            "min_guests": t.min_guests,
            "base_price_per_guest": t.base_price_per_guest,
            "real_dishes_extra_per_guest": t.real_dishes_extra_per_guest or 0.0,
            "is_tray_menu": t.is_tray_menu,
            "setting_surcharge": t.setting_surcharge,
            "tray_tablecloths": t.tray_tablecloths,
            "kosher_type": getattr(t, 'kosher_type', 'פרווה') or 'פרווה',
            "sub_meals": sub_meals,
            "categories": direct_categories,
        }

    # ── Dishes for a category (standard vs upgrades) ──────────────────

    def get_all_categories_grouped(self) -> list[dict]:
        """Return all categories grouped by menu template, for dish assignment UI."""
        templates = self.repo.get_all_templates()
        result = []
        for t in templates:
            menu_type = t.menu_type.value if hasattr(t.menu_type, "value") else str(t.menu_type)
            categories = []

            # Direct categories (non-sub-meal templates)
            for cat in (t.categories or []):
                categories.append({
                    "id": cat.id,
                    "name_hebrew": cat.name_hebrew,
                    "name": cat.name,
                    "sub_meal_name": None,
                })

            # Sub-meal categories
            for sm in (t.sub_meals or []):
                for cat in (sm.categories or []):
                    categories.append({
                        "id": cat.id,
                        "name_hebrew": cat.name_hebrew,
                        "name": cat.name,
                        "sub_meal_name": sm.name,
                    })

            result.append({
                "template_id": t.id,
                "menu_type": menu_type,
                "template_name": t.name,
                "kosher_type": t.kosher_type,
                "allowed_dish_kosher": allowed_dish_kosher(t.kosher_type),
                "categories": categories,
            })
        return result

    def get_dishes_for_category(
        self, category_id: int, include_upgrades: bool = True
    ) -> dict:
        """Return dishes for a category, separated into standard and upgrade lists."""
        category = self.db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
        if not category:
            raise AppException(404, "קטגוריה לא נמצאה")

        mappings = self.repo.get_dishes_for_category(category_id)
        standard_dishes = []
        upgrade_dishes = []

        for m in mappings:
            dish = self.db.query(Dish).filter(Dish.id == m.dish_id).first()
            if dish and not dish.is_deleted:
                dish_info = {
                    "mapping_id": m.id,
                    "dish_id": m.dish_id,
                    "dish_name": dish.name,
                    "dish_kosher_type": dish.kosher_type.value if hasattr(dish.kosher_type, "value") else str(dish.kosher_type),
                    "default_serving_mode": m.default_serving_mode,
                            "is_upgrade": m.is_upgrade,
                    "extra_charge": m.extra_charge,
                    "units_per_guest": m.units_per_guest,
                    "shares_with_id": m.shares_with_id,
                    "tray_quantity": m.tray_quantity,
                    "tray_price": m.tray_price,
                    "tray_cost": m.tray_cost,
                    "tray_packaging": m.tray_packaging,
                    "base_price": dish.base_price,
                    "dish_client_price": dish.client_price,
                    "dish_serving_size": dish.serving_size if hasattr(dish, 'serving_size') else None,
                    "dish_description": dish.description if hasattr(dish, 'description') else None,
                    "display_order": m.display_order,
                }
                if m.is_upgrade:
                    upgrade_dishes.append(dish_info)
                else:
                    standard_dishes.append(dish_info)

        return {
            "category_id": category.id,
            "category_name": category.name,
            "category_name_hebrew": category.name_hebrew,
            "quota": category.quota,
            "quota_description": category.quota_description,
            "standard_dishes": standard_dishes,
            "upgrade_dishes": upgrade_dishes if include_upgrades else [],
        }

    # ── Validation ────────────────────────────────────────────────────

    def validate_selection(self, category_id: int, count: int, guest_count: int = 0) -> dict:
        """Check if a number of selected dishes matches the category quota."""
        cat = self.db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
        if not cat:
            raise AppException(404, "קטגוריה לא נמצאה")

        effective_quota = self._effective_quota(cat, guest_count)
        ok = count <= effective_quota if effective_quota else True
        return {
            "category_id": cat.id,
            "category_name": cat.name_hebrew,
            "quota": effective_quota,
            "selected": count,
            "is_valid": ok,
            "message": "" if ok else f"בקטגוריה '{cat.name_hebrew}' ניתן לבחור עד {effective_quota} מנות, נבחרו {count}",
        }

    def get_category_progress(self, category_id: int, selected_count: int, guest_count: int = 0) -> dict:
        cat = self.db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
        if not cat:
            raise AppException(404, "קטגוריה לא נמצאה")
        effective_quota = self._effective_quota(cat, guest_count)
        return {
            "category_id": cat.id,
            "category_name": cat.name_hebrew,
            "quota": effective_quota,
            "selected": selected_count,
            "remaining": max(0, (effective_quota or 0) - selected_count),
        }

    def _effective_quota(self, cat: MenuCategory, guest_count: int) -> Optional[int]:
        return effective_quota(cat, guest_count)

    # ── Template CRUD ─────────────────────────────────────────────────

    def _ensure_free_name(self, name: str | None, template_id: int | None = None) -> None:
        """Events point at their menu by its name, so two menus with one name cannot be told apart."""
        key = " ".join((name or "").split())
        if not key:
            return
        for other in self.db.query(MenuTemplate).filter(
                MenuTemplate.is_deleted == False, MenuTemplate.id != (template_id or 0)):  # noqa: E712
            if key == " ".join((other.name or "").split()):
                raise AppException(409, f"כבר קיים תפריט בשם '{key}'. יש לבחור שם אחר.")
            if key == " ".join(str(other.menu_type or "").split()):
                raise AppException(409, f"'{key}' הוא השם הקודם של התפריט '{other.name}', "
                                        f"ואירועים קיימים עדיין רשומים עליו. יש לבחור שם אחר.")

    def _free_deleted_name(self, name: str) -> None:
        """A deleted menu kept its unique key, so its name could never be used again."""
        for old in self.db.query(MenuTemplate).filter(MenuTemplate.is_deleted == True, MenuTemplate.menu_type == name):  # noqa: E712
            old.menu_type = f"{name[:70]} (נמחק {old.id})"
        self.db.flush()

    @staticmethod
    def _reject_empty(model, data: dict) -> None:
        for key, value in data.items():
            column = model.__table__.columns.get(key)
            if value is None and column is not None and not column.nullable:
                raise AppException(422, f"יש למלא {FIELD_LABELS.get(key, 'את כל פרטי החובה')}.")

    def _ensure_parent(self, data: dict) -> None:
        """A category must belong to a menu, or to a meal inside one."""
        for key, model, message in (("template_id", MenuTemplate, "התפריט לא נמצא"), ("sub_meal_id", MenuSubMeal, "הסעודה לא נמצאה")):
            if data.get(key) and not self.db.query(model).filter(model.id == data[key], model.is_deleted == False).first():  # noqa: E712
                raise AppException(404, message)

    def _calculation_config(self) -> dict:
        return CalculationConfigService(self.db).get()

    def _check_row(self, key: str) -> None:
        if key and all(row["key"] != key for row in self._calculation_config()["menu_rows"]):
            raise AppException(422, "השורה שנבחרה כבר לא קיימת בהגדרות. יש לבחור שוב")

    def create_template(self, data: dict) -> dict:
        TableSettingService(self.db).validate_menu(data)
        self._ensure_free_name(data.get("name"))
        self._free_deleted_name(data.get("name", ""))
        # menu_type is derived from name (internal, not exposed to UI)
        data['menu_type'] = data.get('name', '')
        # Not linked to a calculation row = the default row of Settings (user 2026-12-28), whatever the name is.
        data['tablecloth_profile'] = data.get('tablecloth_profile') or ''
        self._check_row(data['tablecloth_profile'])
        template = MenuTemplate(**data)
        self.db.add(template)
        self.db.commit()
        self.db.refresh(template)
        logger.info(f"תבנית תפריט נוצרה: {template.name} (ID={template.id})")
        return self._template_response(template)

    def update_template(self, template_id: int, data: dict) -> dict:
        TableSettingService(self.db).validate_menu(data)
        # The calculation row is chosen in the menu dialog or in Settings ("" = the default row). Approved
        # events keep the row of their approval; drafts recalculate.
        if data.get('tablecloth_profile') is None:
            data.pop('tablecloth_profile', None)
        else:
            self._check_row(data['tablecloth_profile'])
        t = (
            self.db.query(MenuTemplate)
            .filter(MenuTemplate.id == template_id, MenuTemplate.is_deleted == False)  # noqa: E712
            .first()
        )
        if not t:
            raise AppException(404, "תבנית תפריט לא נמצאה")
        self._reject_empty(MenuTemplate, data)
        if data.get("name") and data["name"] != t.name:
            self._ensure_free_name(data["name"], template_id)
        # Keep menu_type stable when the display name changes. Existing events
        # may still reference this key; lookups also accept the current name.
        for key, value in data.items():
            setattr(t, key, value)
        self.db.commit()
        self.db.refresh(t)
        logger.info(f"תבנית תפריט עודכנה: {t.name} (ID={t.id})")
        return self._template_response(t)

    def delete_template(self, template_id: int) -> dict:
        t = (
            self.db.query(MenuTemplate)
            .filter(MenuTemplate.id == template_id, MenuTemplate.is_deleted == False)  # noqa: E712
            .first()
        )
        if not t:
            raise AppException(404, "תבנית תפריט לא נמצאה")
        ensure_unused(t.name, UsageService(self.db).menu(t), "להחליף קודם את התפריט באירועים האלה.")
        t.is_deleted = True
        self.db.commit()
        logger.info(f"תבנית תפריט נמחקה: {t.name} (ID={t.id})")
        return {"message": "תבנית תפריט נמחקה בהצלחה"}

    # ── SubMeal CRUD ──────────────────────────────────────────────────

    def get_sub_meal(self, sub_meal_id: int) -> dict:
        sm = self.db.query(MenuSubMeal).filter(MenuSubMeal.id == sub_meal_id).first()
        if not sm:
            raise AppException(404, "תת-סעודה לא נמצאה")
        return self._sub_meal_response(sm)

    def _sub_meal_response(self, sm: MenuSubMeal) -> dict:
        return {
            "id": sm.id,
            "template_id": sm.template_id,
            "name": sm.name,
            "display_order": sm.display_order,
            "is_splittable": sm.is_splittable,
            "split_extra_charge": sm.split_extra_charge,
            "categories": [
                {
                    "id": cat.id,
                    "name": cat.name,
                    "name_hebrew": cat.name_hebrew,
                    "display_order": cat.display_order,
                    "quota": cat.quota,
                }
                for cat in sm.categories
            ],
        }

    def create_sub_meal(self, data: dict) -> dict:
        # Verify template exists
        template_id = data.get("template_id")
        template = self.db.query(MenuTemplate).filter(MenuTemplate.id == template_id).first()
        if not template:
            raise AppException(404, "תבנית תפריט לא נמצאה")

        sm = MenuSubMeal(**data)
        self.db.add(sm)
        self.db.commit()
        self.db.refresh(sm)
        logger.info(f"תת-סעודה נוצרה: {sm.name} (ID={sm.id}) בתפריט {template.name}")
        return self._sub_meal_response(sm)

    def update_sub_meal(self, sub_meal_id: int, data: dict) -> dict:
        sm = self.db.query(MenuSubMeal).filter(MenuSubMeal.id == sub_meal_id).first()
        if not sm:
            raise AppException(404, "תת-סעודה לא נמצאה")
        self._reject_empty(MenuSubMeal, data)
        for key, value in data.items():
            setattr(sm, key, value)
        self.db.commit()
        self.db.refresh(sm)
        logger.info(f"תת-סעודה עודכנה: {sm.name} (ID={sm.id})")
        return self._sub_meal_response(sm)

    def delete_sub_meal(self, sub_meal_id: int) -> dict:
        sm = self.db.query(MenuSubMeal).filter(MenuSubMeal.id == sub_meal_id).first()
        if not sm:
            raise AppException(404, "תת-סעודה לא נמצאה")
        ensure_unused(sm.name, UsageService(self.db).sub_meal(sub_meal_id), "להסיר קודם את המנות שלה מהאירועים האלה.")
        self._hand_over_sharers([mapping for cat in sm.categories for mapping in cat.dish_mappings])
        self.db.delete(sm)  # Hard delete with cascade to categories
        self.db.commit()
        logger.info(f"תת-סעודה נמחקה: {sm.name} (ID={sub_meal_id})")
        return {"message": "תת-סעודה נמחקה בהצלחה"}

    # ── Category CRUD ─────────────────────────────────────────────────

    def create_category(self, data: dict) -> dict:
        self._ensure_parent(data)
        cat = MenuCategory(**data)
        self.db.add(cat)
        self.db.commit()
        self.db.refresh(cat)
        logger.info(f"קטגוריה נוצרה: {cat.name_hebrew} (ID={cat.id})")
        return {
            "id": cat.id,
            "name": cat.name,
            "name_hebrew": cat.name_hebrew,
            "description": cat.description,
            "display_order": cat.display_order,
            "quota": cat.quota,
            "is_required": cat.is_required,
            "tray_quantity": cat.tray_quantity,
            "tray_price": cat.tray_price,
            "tray_cost": cat.tray_cost,
            "units_per_guest": cat.units_per_guest,
        }

    def update_category(self, category_id: int, data: dict) -> dict:
        cat = self.db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
        if not cat:
            raise AppException(404, "קטגוריה לא נמצאה")
        self._reject_empty(MenuCategory, data)
        self._ensure_parent(data)
        for key, value in data.items():
            setattr(cat, key, value)
        self.db.commit()
        self.db.refresh(cat)
        logger.info(f"קטגוריה עודכנה: {cat.name_hebrew} (ID={cat.id})")
        return {
            "id": cat.id,
            "name": cat.name,
            "name_hebrew": cat.name_hebrew,
            "description": cat.description,
            "display_order": cat.display_order,
            "quota": cat.quota,
            "is_required": cat.is_required,
            "tray_quantity": cat.tray_quantity,
            "tray_price": cat.tray_price,
            "tray_cost": cat.tray_cost,
            "units_per_guest": cat.units_per_guest,
        }

    def delete_category(self, category_id: int) -> dict:
        cat = self.db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
        if not cat:
            raise AppException(404, "קטגוריה לא נמצאה")
        ensure_unused(cat.name_hebrew, UsageService(self.db).categories([category_id]),
                      "להסיר קודם את המנות שלה מהאירועים האלה.")
        self._hand_over_sharers(cat.dish_mappings)
        self.db.delete(cat)
        self.db.commit()
        logger.info(f"קטגוריה נמחקה: {cat.name_hebrew} (ID={cat.id})")
        return {"message": "קטגוריה נמחקה בהצלחה"}

    # ── Dish Mapping CRUD ─────────────────────────────────────────────

    def _ensure_kosher_match(self, dish_id: int, category_id: int) -> None:
        dish = self.db.query(Dish).filter(Dish.id == dish_id).first()
        category = self.db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
        if not dish or not category:
            return
        template = category.template or (category.sub_meal.template if category.sub_meal else None)
        if template and not is_dish_allowed_in_menu(template.kosher_type, dish.kosher_type):
            raise AppException(400, kosher_conflict_message(dish.name, dish.kosher_type, template.name, template.kosher_type))

    def add_dish_mapping(self, data: dict) -> dict:
        if not self.db.query(Dish).filter(Dish.id == data.get("dish_id"), Dish.is_deleted == False).first():  # noqa: E712
            raise AppException(404, "המנה לא נמצאה")
        if not self.db.query(MenuCategory).filter(MenuCategory.id == data.get("category_id")).first():
            raise AppException(404, "הקטגוריה לא נמצאה")
        self._ensure_kosher_match(data.get("dish_id"), data.get("category_id"))
        self._check_sharing(None, data)
        mapping = DishMenuMapping(**data)
        self.db.add(mapping)
        self.db.commit()
        self.db.refresh(mapping)
        dish = self.db.query(Dish).filter(Dish.id == mapping.dish_id).first()
        logger.info(f"מנה שויכה לקטגוריה: dish_id={mapping.dish_id}, category_id={mapping.category_id}")
        return {
            "id": mapping.id,
            "dish_id": mapping.dish_id,
            "category_id": mapping.category_id,
            "default_serving_mode": mapping.default_serving_mode,
            "is_upgrade": mapping.is_upgrade,
            "extra_charge": mapping.extra_charge,
            "units_per_guest": mapping.units_per_guest,
            "shares_with_id": mapping.shares_with_id,
            "tray_quantity": mapping.tray_quantity,
            "tray_price": mapping.tray_price,
            "tray_cost": mapping.tray_cost,
            "tray_packaging": mapping.tray_packaging,
            "display_order": mapping.display_order,
            "dish_name": dish.name if dish else None,
        }

    def update_dish_mapping(self, mapping_id: int, data: dict) -> dict:
        mapping = self.db.query(DishMenuMapping).filter(DishMenuMapping.id == mapping_id).first()
        if not mapping:
            raise AppException(404, "שיוך מנה לא נמצא")
        if "dish_id" in data or "category_id" in data:
            self._ensure_kosher_match(data.get("dish_id", mapping.dish_id), data.get("category_id", mapping.category_id))
        self._check_sharing(mapping, data)
        for key, value in data.items():
            setattr(mapping, key, value)
        if "units_per_guest" in data:
            self._update_sharers(mapping)
        self.db.commit()
        self.db.refresh(mapping)
        dish = self.db.query(Dish).filter(Dish.id == mapping.dish_id).first()
        return {
            "id": mapping.id,
            "dish_id": mapping.dish_id,
            "category_id": mapping.category_id,
            "default_serving_mode": mapping.default_serving_mode,
            "is_upgrade": mapping.is_upgrade,
            "extra_charge": mapping.extra_charge,
            "units_per_guest": mapping.units_per_guest,
            "shares_with_id": mapping.shares_with_id,
            "tray_quantity": mapping.tray_quantity,
            "tray_price": mapping.tray_price,
            "tray_cost": mapping.tray_cost,
            "tray_packaging": mapping.tray_packaging,
            "display_order": mapping.display_order,
            "dish_name": dish.name if dish else None,
        }

    def _check_sharing(self, mapping: DishMenuMapping | None, data: dict) -> None:
        """A dish shares the amount of one other dish of its menu. Dishes that shared with this one move along,
        and it keeps a copy of the amount, so it still has one when the other dish leaves the menu."""
        target_id = data.get("shares_with_id")
        if target_id is None:
            if mapping is not None and mapping.shares_with_id and data.get("units_per_guest", mapping.units_per_guest) != mapping.units_per_guest:
                data["shares_with_id"] = None  # a number of its own ends the sharing
            return
        target = self.db.get(DishMenuMapping, target_id)
        while target and target.shares_with_id:
            target = self.db.get(DishMenuMapping, target.shares_with_id)
        category = self.db.get(MenuCategory, data.get("category_id") or mapping.category_id)
        menu = lambda cat: cat.template_id or (cat.sub_meal.template_id if cat.sub_meal else None)  # noqa: E731
        if not target or target.is_deleted or target is mapping or menu(target.category) != menu(category):
            raise AppException(400, "אפשר לחלק כמות רק עם מנה אחרת מאותו תפריט")
        if target.units_per_guest is None:
            raise AppException(400, "קודם קובעים כמות למנה השנייה, ואז בוחרים לחלק איתה")
        data.update(shares_with_id=target.id, units_per_guest=target.units_per_guest)
        if mapping is not None:
            self.db.query(DishMenuMapping).filter(DishMenuMapping.shares_with_id == mapping.id).update(
                {"shares_with_id": target.id, "units_per_guest": target.units_per_guest})

    def _update_sharers(self, mapping: DishMenuMapping) -> None:
        """The dishes that share this amount keep a copy of it."""
        self.db.query(DishMenuMapping).filter(DishMenuMapping.shares_with_id == mapping.id).update(
            {"units_per_guest": mapping.units_per_guest, **({} if mapping.units_per_guest is not None else {"shares_with_id": None})})

    def _hand_over_sharers(self, leaving: list[DishMenuMapping]) -> None:
        """Dishes leave the menu: those that shared their amount go on sharing it with each other."""
        ids = [mapping.id for mapping in leaving]
        for mapping in leaving:
            sharers = self.db.query(DishMenuMapping).filter(
                DishMenuMapping.shares_with_id == mapping.id, DishMenuMapping.id.not_in(ids),
                DishMenuMapping.is_deleted == False).order_by(DishMenuMapping.id).all()  # noqa: E712
            for sharer in sharers:
                sharer.shares_with_id = None if sharer is sharers[0] else sharers[0].id

    def remove_dish_mapping(self, mapping_id: int) -> dict:
        mapping = self.db.query(DishMenuMapping).filter(DishMenuMapping.id == mapping_id).first()
        if not mapping:
            raise AppException(404, "שיוך מנה לא נמצא")
        self._hand_over_sharers([mapping])
        mapping.is_deleted = True
        self.db.commit()
        logger.info(f"שיוך מנה נמחק: ID={mapping_id}")
        return {"message": "שיוך מנה נמחק בהצלחה"}
