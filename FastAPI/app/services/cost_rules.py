"""One price rule for products and one cost rule for dishes (backend only).

Product price: `price_per_unit` is the price of one stock unit (one kg, one
bottle). Products saved from the product form leave it 0 and fill
`estimated_price`, which is the price of one package, so the unit price is
`estimated_price / package_quantity`. A 0 price counts as missing.

Dish cost: base_price is the cost PER GUEST = sum(recipe line in the product's
unit × product unit price) ÷ serving_size (how many guests one recipe feeds).
"""
from __future__ import annotations

from typing import Optional


def product_unit_price(product) -> Optional[float]:
    if product is None:
        return None
    if product.price_per_unit and product.price_per_unit > 0:
        return float(product.price_per_unit)
    if product.estimated_price and product.estimated_price > 0:
        return float(product.estimated_price) / float(product.package_quantity or 1)
    return None


def package_price(product) -> Optional[float]:
    """The price the product form shows and edits: of one package, as the calculations use it."""
    if product.price_per_unit and product.price_per_unit > 0:
        return round(float(product.price_per_unit) * float(product.package_quantity or 1), 2)
    return product.estimated_price


def ingredient_cost(ingredient, conversions) -> Optional[float]:
    """Cost of one recipe line; None when the price or the unit conversion is unknown."""
    product = ingredient.product
    price = product_unit_price(product)
    if price is None or ingredient.quantity is None or not ingredient.unit:
        return None
    try:
        quantity = conversions.calculate_inventory_deduction(
            ingredient.quantity, ingredient.unit, product.unit, product.package_quantity or 1)
    except Exception:
        return None  # no conversion defined: unknown, never a wrong number
    return float(quantity) * price


def dish_cost_per_guest(dish, conversions) -> Optional[float]:
    """None when any line is unknown, so a partial sum is never shown as the cost."""
    lines = list(dish.ingredients or [])
    if not lines or not dish.serving_size or dish.serving_size <= 0:
        return None
    total = 0.0
    for line in lines:
        cost = ingredient_cost(line, conversions)
        if cost is None:
            return None
        total += cost
    return round(total / float(dish.serving_size), 2)


def unconvertible_lines(dish, conversions) -> list[str]:
    """Recipe lines whose unit cannot be converted to the product's stock unit."""
    missing = []
    for line in dish.ingredients or []:
        product = line.product
        if product is None or line.quantity is None or not line.unit:
            continue
        try:
            conversions.calculate_inventory_deduction(line.quantity, line.unit, product.unit, product.package_quantity or 1)
        except Exception:
            unit = product.unit.value if hasattr(product.unit, "value") else str(product.unit)
            missing.append(f"{product.name}: {line.unit} ← {unit}")
    return missing
