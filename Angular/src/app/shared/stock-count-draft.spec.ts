import { StockCountDraft } from './stock-count-draft';

describe('StockCountDraft', () => {
  it('returns only changed, valid rows', () => {
    const draft = new StockCountDraft();
    draft.start([
      { id: 1, quantityInStock: 10 },
      { id: 2, quantityInStock: 5 },
      { id: 3, quantityInStock: 0 },
      { quantityInStock: 7 }
    ]);
    expect(draft.active).toBeTrue();
    expect(draft.changes()).toEqual([]);

    draft.values[1] = 12;
    draft.values[2] = null;
    draft.values[3] = 0;
    expect(draft.isChanged(1)).toBeTrue();
    expect(draft.isChanged(2)).toBeFalse();
    expect(draft.changes()).toEqual([{ id: 1, quantity: 12 }]);

    draft.reset();
    expect(draft.active).toBeFalse();
    expect(draft.changes()).toEqual([]);
  });
});
