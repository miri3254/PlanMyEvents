/**
 * UI-only state for the "stock count" mode in the products/tools tables:
 * the whole stock column becomes editable and only changed rows are saved.
 * No business logic here — saving goes through the regular partial PUT.
 */
export class StockCountDraft {
  active = false;
  values: Record<number, number | null> = {};
  private original: Record<number, number> = {};

  start(items: { id?: number; quantityInStock?: number }[]): void {
    this.values = {};
    this.original = {};
    for (const item of items) {
      if (!item.id) continue;
      const qty = Number(item.quantityInStock ?? 0);
      this.values[item.id] = qty;
      this.original[item.id] = qty;
    }
    this.active = true;
  }

  isChanged(id: number | undefined): boolean {
    if (!id || !(id in this.original)) return false;
    const value = this.values[id];
    return value !== null && value !== undefined && value !== this.original[id];
  }

  /** Changed rows with a valid (non-empty, non-negative) quantity. */
  changes(): { id: number; quantity: number }[] {
    return Object.keys(this.original)
      .map(Number)
      .filter(id => this.isChanged(id) && (this.values[id] as number) >= 0)
      .map(id => ({ id, quantity: this.values[id] as number }));
  }

  reset(): void {
    this.active = false;
    this.values = {};
    this.original = {};
  }
}
