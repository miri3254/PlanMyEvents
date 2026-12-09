import { groupEquipment, warningLinks } from './equipment-list.component';

describe('equipment list', () => {
  const row = (name: string, parts: any[], price = 0) => ({
    name, quantity: parts.reduce((s, p) => s + p.quantity, 0), unit: 'יחידות', source_type: parts[0].source_type, item_type: 'tool',
    is_reusable: false, available_in_stock: 0, reserved_quantity: 0, available_after_reservations: 0, shortage: 0,
    need_to_buy_quantity: 0, estimated_price: price, details: { contributions: parts },
  }) as any;

  it('groups lines by the source that needs most of them, table setting first', () => {
    const groups = groupEquipment([
      row('כף יפה', [{ source_type: 'serving', quantity: 26 }, { source_type: 'manual_tool', quantity: 2 }], 5),
      row('צלחת', [{ source_type: 'table_setting', quantity: 100 }], 35),
    ]);
    expect(groups.map(g => g.label)).toEqual(['עריכת שולחן לסועד', 'הגשת מנות']);
    expect(groups[1].cost).toBe(5);
  });

  it('links a dish serving warning to the dish and to the defaults', () => {
    const w = warningLinks('אורז: אין כלי הגשה למנה. יש לבחור ערכה', [{ id: 7, name: 'אורז' }]);
    expect(w.links[0].query).toEqual({ dish: 7, tab: 'serving' });
    expect(w.links[1].query).toEqual({ tab: 'defaults' });
    expect(warningLinks('עריכת שולחן: יש לקשר מפית', []).links[0].query).toEqual({ tab: 'table-setting' });
  });
});
