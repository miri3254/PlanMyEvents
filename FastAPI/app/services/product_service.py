"""
Product service — CRUD + bulk operations for stock products.
"""

import math
from typing import Optional
from contextlib import contextmanager
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.repositories.product_repo import ProductRepository
from app.repositories.audit_repo import AuditRepository
from app.models.product import Product
from app.core.enums import AuditAction, UnitType
from app.schemas.product import ProductCreate, ProductUpdate, ProductResponse
from app.services.usage_service import UsageService, bulk_delete_message, ensure_unused
from app.services.cost_rules import package_price
from app.services import product_categories
from app.utils.errors import AppException
from app.utils.app_logging import logger
from app.utils.validation_messages import hebrew_detail


class ProductService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ProductRepository(db)
        self.audit = AuditRepository(db)

    def _get_or_404(self, product_id: int) -> Product:
        product = self.repo.get_by_id(product_id)
        if not product:
            raise AppException(404, "מוצר לא נמצא")
        return product

    def _response(self, product: Product) -> dict:
        return ProductResponse.from_model(product).model_dump()

    # ── LIST / GET ────────────────────────────────────────────────────

    def get_products(self, **kwargs) -> tuple[list[dict], int]:
        products, total = self.repo.get_list(**kwargs)
        return [self._response(p) for p in products], total

    def get_product(self, product_id: int) -> dict:
        product = self._get_or_404(product_id)
        return self._response(product)

    def get_low_stock(self) -> list[dict]:
        products = self.repo.get_low_stock()
        return [self._response(p) for p in products]

    # ── CREATE / UPDATE / DELETE ──────────────────────────────────────

    def _validate_drink(self, payload: dict, product: Product | None = None) -> None:
        kind = payload.get("drink_type", product.drink_type if product else None)
        unit = payload.get("unit", product.unit if product else UnitType.UNIT)
        if not kind:
            return
        if unit != UnitType.UNIT:
            raise AppException(422, "שתייה נספרת במלאי לפי בקבוקים, ולכן יחידת המידה צריכה להיות 'יחידות'")
        duplicate = self.db.query(Product).filter(
            Product.drink_type == kind, Product.is_deleted == False,  # noqa: E712
            Product.id != (product.id if product else -1),
        ).first()
        if duplicate:
            raise AppException(409, "כבר יש במלאי מוצר לסוג השתייה הזה. אפשר לעדכן את הכמות שלו")

    @contextmanager
    def _drink_conflict(self):
        try:
            yield
        except IntegrityError as exc:
            self.db.rollback()
            if "drink_type" not in str(exc.orig):
                raise
            raise AppException(409, "כבר יש במלאי מוצר לסוג השתייה הזה") from exc

    def create_product(self, data: ProductCreate) -> dict:
        self._validate_drink(data.model_dump())
        data.category = product_categories.known(self.db, data.category)
        db_product = Product(**data.model_dump())
        with self._drink_conflict():
            self.repo.create(db_product)
            self.audit.log("product", db_product.id, AuditAction.CREATED.value)
            self.db.commit()
        self.db.refresh(db_product)
        logger.info(f"מוצר נוצר: {db_product.name} (ID={db_product.id})")
        return self._response(db_product)

    def update_product(self, product_id: int, data: ProductUpdate) -> dict:
        product = self._get_or_404(product_id)
        update_data = data.model_dump(exclude_unset=True)
        self._validate_drink(update_data, product)
        self._use_typed_price(update_data, product)
        if update_data.get("category"):
            update_data["category"] = product_categories.known(self.db, update_data["category"])
        else:
            update_data.pop("category", None)
        with self._drink_conflict():
            old_kosher = product.kosher_type
            self.repo.update(product, update_data)
            if update_data.keys() & {"price_per_unit", "estimated_price", "package_quantity", "unit"}:
                from app.services.dish_service import DishService  # local: avoid an import cycle
                DishService(self.db).recalc_costs_for_product(product_id)
            # The form sends every field, so only a real change may touch the dishes.
            if "kosher_type" in update_data and update_data["kosher_type"] != getattr(old_kosher, "value", old_kosher):
                from app.services.dish_service import DishService  # local: avoid an import cycle
                self.db.refresh(product)  # the new value as its enum
                DishService(self.db).sync_kosher_for_product(product_id)
            self.audit.log("product", product_id, AuditAction.UPDATED.value)
            self.db.commit()
        return self._response(self.repo.get_by_id(product_id))

    def apply_receipt(self, rows: list) -> dict:
        """Everything on a receipt, or nothing: a row that cannot be saved is named and no stock moves,
        so trying again never adds the same rows twice."""
        updated = created = 0
        problems: list[str] = []
        for number, row in enumerate(rows, start=1):
            name = (row.edited_name or "").strip() or row.name.strip()
            label = f"שורה {number}" + (f" ({name[:40]})" if name else "")
            try:
                if not math.isfinite(row.quantity) or row.quantity <= 0:
                    raise AppException(422, "הכמות חייבת להיות גדולה מ־0")
                if row.matched_product_id:
                    product = self._get_or_404(row.matched_product_id)
                    # Added in the database itself, never from a value read earlier.
                    self.db.query(Product).filter(Product.id == product.id).update(
                        {"quantity_in_stock": func.round(func.coalesce(Product.quantity_in_stock, 0) + row.quantity, 4)},
                        synchronize_session=False)
                    self.audit.log("product", product.id, AuditAction.UPDATED.value, {"receipt": row.quantity})
                    updated += 1
                elif row.is_new:
                    data = ProductCreate(name=name, quantity_in_stock=row.quantity,
                                         price_per_unit=row.unit_price, estimated_price=row.unit_price)
                    product = Product(**data.model_dump())
                    self.repo.create(product)
                    self.audit.log("product", product.id, AuditAction.CREATED.value)
                    created += 1
            except ValidationError as exc:
                problems.append(f"{label}: {hebrew_detail(exc.errors()).rstrip('.')}")
            except AppException as exc:
                problems.append(f"{label}: {exc.detail.rstrip('.')}")
        if problems:
            self.db.rollback()
            raise AppException(422, "הקבלה לא נשמרה ושום מלאי לא השתנה. " + ". ".join(problems) + ".")
        self.db.commit()
        logger.info(f"Receipt saved: {updated} updated, {created} created")
        return {"success": True, "updated": updated, "created": created}

    @staticmethod
    def _use_typed_price(data: dict, product: Product) -> None:
        """The form has one price: of a package (estimated_price). An older price per unit used to win
        over it silently, so a new price or package size typed there now replaces the old unit price."""
        if not product.price_per_unit or data.get("price_per_unit", product.price_per_unit) != product.price_per_unit:
            return
        shown = package_price(product)
        price = data.get("estimated_price", shown)
        package = data.get("package_quantity", product.package_quantity)
        if price is None:  # the price was erased
            data["price_per_unit"] = None
            return
        if abs(price - (shown or 0)) > 0.005 or (package or 1) != (product.package_quantity or 1):
            data["price_per_unit"] = None
            data["estimated_price"] = price

    def delete_product(self, product_id: int) -> dict:
        product = self._get_or_404(product_id)
        ensure_unused(product.name, UsageService(self.db).product(product_id), "להסיר אותו קודם מהמקומות האלה, או להשאיר אותו במלאי 0.")
        self.repo.soft_delete(product)
        self.audit.log("product", product_id, AuditAction.DELETED.value)
        self.db.commit()
        return {"success": True, "message": "המוצר נמחק בהצלחה"}

    # ── BULK ──────────────────────────────────────────────────────────

    def bulk_delete(self, ids: list[int]) -> dict:
        deleted, blocked = 0, []
        usage = UsageService(self.db)
        for product_id in ids:
            product = self.repo.get_by_id(product_id)
            if product and usage.product(product_id):
                blocked.append(product.name)
            elif product:
                self.repo.soft_delete(product)
                self.audit.log("product", product_id, AuditAction.DELETED.value)
                deleted += 1
        self.db.commit()
        return {
            "success": True,
            "message": bulk_delete_message(deleted, blocked),
            "count": deleted,
            "deleted_count": deleted,
        }

    def bulk_create(self, items: list[ProductCreate]) -> dict:
        seen = set()
        for item in items:
            self._validate_drink(item.model_dump())
            item.category = product_categories.known(self.db, item.category)
            if item.drink_type and item.drink_type in seen:
                raise AppException(409, "יש יותר ממוצר אחד לאותו סוג שתייה")
            seen.add(item.drink_type)
        products = [Product(**item.model_dump()) for item in items]
        with self._drink_conflict():
            created = self.repo.bulk_create(products)
            self.db.commit()
        logger.info(f"נוצרו {len(created)} מוצרים בבאלק")
        return {"success": True, "message": f"נוספו {len(created)} מוצרים", "count": len(created)}
