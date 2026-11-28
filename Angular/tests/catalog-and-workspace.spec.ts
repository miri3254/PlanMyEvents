import { expect, Page, test } from '@playwright/test';

const now = new Date().toISOString();

const lookupData = {
  event_categories: ['בר מצווה'],
  kosher_types: ['פרווה', 'חלבי', 'בשרי'],
  measurement_units: ['יחידות', 'ק"ג', 'ליטר'],
  product_categories: ['ירקות', 'מוצרי ניקיון'],
  inventory_statuses: ['במלאי', 'מלאי נמוך', 'אין במלאי'],
  event_statuses: ['טיוטה', 'מאושר'],
  tool_categories: ['כלי הגשה'],
  tool_sub_categories: ['חד פעמי', 'אמיתי'],
  dish_yield_units: ['יחידות']
};

const profitability = {
  period_start: '2026-11-01',
  period_end: '2026-11-30',
  period_label: '30 ימים אחרונים',
  total_revenue: 12000,
  total_cost: 7000,
  total_profit: 5000,
  profit_margin_percent: 41.67,
  revenue_vs_last_period: 5,
  profit_vs_last_period: 4,
  events_vs_last_period: 1,
  total_events: 3,
  completed_events: 2,
  total_guests: 180,
  avg_revenue_per_event: 4000,
  avg_profit_per_event: 1666.67,
  avg_profit_per_guest: 27.78,
  expense_by_category: [],
  monthly_trends: [],
  events_profitability: []
};

async function mockManagementApi(page: Page) {
  // Typography is not part of these functional journeys. Avoid a third-party
  // font response delaying Firefox navigation and masking the UI under test.
  await page.route('https://fonts.googleapis.com/**', route => route.abort());
  await page.route('https://fonts.gstatic.com/**', route => route.abort());

  const products = [
    {
      id: 1,
      name: 'מוצר בדיקה',
      category: 'ירקות',
      unit: 'יחידות',
      package_quantity: 1,
      estimated_price: 12,
      quantity_in_stock: 10,
      min_stock_level: 2,
      inventory_status: 'במלאי',
      created_at: now,
      updated_at: now
    },
    {
      id: 2,
      name: 'סירופ בדיקה',
      category: 'מוצרי ניקיון',
      unit: 'ליטר',
      package_quantity: 1,
      estimated_price: 8,
      quantity_in_stock: 0,
      min_stock_level: 1,
      inventory_status: 'אין במלאי',
      created_at: now,
      updated_at: now
    }
  ];
  const tools = [
    {
      id: 1,
      name: 'מלקחיים לבדיקה',
      category: 'כלי הגשה',
      sub_category: 'אמיתי',
      quantity_in_stock: 10,
      min_stock_level: 2,
      price_per_unit: 15,
      inventory_status: 'במלאי',
      created_at: now,
      updated_at: now
    },
    {
      id: 2,
      name: 'צלחת בדיקה',
      category: 'כלי הגשה',
      sub_category: 'חד פעמי',
      quantity_in_stock: 0,
      min_stock_level: 1,
      price_per_unit: 1,
      inventory_status: 'אין במלאי',
      created_at: now,
      updated_at: now
    }
  ];
  const dishes = [{
    id: 1,
    name: 'סלט בדיקה',
    kosher_type: 'פרווה',
    serving_size: 10,
    is_active: true,
    ingredients: [],
    serving_dishes: [],
    menu_mappings: [],
    created_at: now,
    updated_at: now
  }];
  const menus = [{
    id: 1,
    name: 'תפריט בדיקה',
    description: 'תפריט לדפדפן',
    min_guests: 20,
    base_price_per_guest: 100,
    is_tray_menu: false,
    kosher_type: 'פרווה',
    categories: [],
    created_at: now,
    updated_at: now
  }];

  await page.route('**/api/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api/, '');
    const json = async (body: unknown, status = 200) => route.fulfill({
      status,
      contentType: 'application/json',
      body: JSON.stringify(body)
    });
    const paged = (items: unknown[]) => ({ items, total: items.length, skip: 0, limit: 200 });

    if (path === '/lookup') return json(lookupData);
    if (path === '/products') {
      if (request.method() === 'POST') {
        const created = { id: products.length + 1, ...request.postDataJSON(), inventory_status: 'במלאי', created_at: now, updated_at: now };
        products.push(created);
        return json(created, 201);
      }
      return json(paged(products));
    }
    if (path === '/tools') {
      if (request.method() === 'POST') {
        const created = { id: tools.length + 1, ...request.postDataJSON(), inventory_status: 'במלאי', created_at: now, updated_at: now };
        tools.push(created);
        return json(created, 201);
      }
      return json(paged(tools));
    }
    if (path === '/dishes') return json(paged(dishes));
    if (path === '/dishes/calculation-presets') return json([]);
    if (path === '/menus') return json(menus);
    if (path === '/menus/categories/all') return json([]);
    if (path === '/unit-conversions') return json([]);
    if (path === '/dashboard/profitability') return json(profitability);
    if (path === '/dashboard/profitability/chart/revenue') return json({ labels: [], revenue_data: [], cost_data: [], profit_data: [], event_count_data: [] });
    if (path === '/dashboard/profitability/chart/expenses') return json({ labels: [], values: [], colors: [] });
    if (path === '/dashboard/stats') return json({ total_events: 3, upcoming_events: 1, total_revenue: 12000, low_stock_count: 1 });
    if (path === '/dashboard/upcoming') return json([]);
    if (path === '/dashboard/low-stock') return json({ alerts: [], total: 0 });
    if (path === '/dashboard/inventory') return json({ total_products: 2, total_value: 20, low_stock_count: 0, out_of_stock_count: 1, healthy_stock_count: 1, value_by_category: [], low_stock_items: [], out_of_stock_items: [] });
    if (path === '/backup/info') return json({ exists: true, size_bytes: 1024, size_mb: 0.001, last_modified: now, path: 'test-backup.db' });
    return json([]);
  });
}

test.describe('Catalog management journeys', () => {
  test.beforeEach(async ({ page }) => {
    await mockManagementApi(page);
  });

  test('products can be searched, switched to cards, and opened for creation', async ({ page }) => {
    await page.goto('/products');
    await expect(page.getByRole('heading', { name: 'ניהול מוצרים' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'מוצר בדיקה' })).toBeVisible();

    await page.getByRole('textbox', { name: 'חיפוש מוצרים, מותגים או ספקים...' }).fill('סירופ');
    await expect(page.getByRole('heading', { name: 'סירופ בדיקה' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'מוצר בדיקה' })).not.toBeVisible();

    await page.getByRole('button', { name: 'כרטיסיות' }).click();
    await expect(page.getByRole('heading', { name: 'סירופ בדיקה' })).toBeVisible();
    await page.getByRole('button', { name: 'מוצר חדש' }).click();
    await expect(page.getByRole('dialog').filter({ hasText: 'מוצר חדש' })).toBeVisible();
  });

  test('a product save refreshes the visible catalog', async ({ page }) => {
    await page.goto('/products');
    await page.getByRole('button', { name: 'מוצר חדש' }).click();
    const dialog = page.getByRole('dialog').filter({ hasText: 'מוצר חדש' });
    const nameInput = dialog.locator('#name');
    await nameInput.click();
    await nameInput.pressSequentially('מוצר שנשמר');
    await dialog.getByRole('button', { name: 'שמור מוצר' }).click();

    await expect(dialog).toBeHidden();
    await expect(page.getByRole('heading', { name: 'מוצר שנשמר' })).toBeVisible();
  });

  test('tools can be searched, switched to cards, and opened for creation', async ({ page }) => {
    await page.goto('/tools');
    await expect(page.getByRole('heading', { name: 'ניהול כלים' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'מלקחיים לבדיקה' })).toBeVisible();

    await page.getByRole('textbox', { name: 'חיפוש כלים, מותגים...' }).fill('צלחת');
    await expect(page.getByRole('heading', { name: 'צלחת בדיקה' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'מלקחיים לבדיקה' })).not.toBeVisible();

    await page.getByRole('button', { name: 'כרטיסיות' }).click();
    await expect(page.getByRole('heading', { name: 'צלחת בדיקה' })).toBeVisible();
    await page.getByRole('button', { name: 'כלי חדש' }).click();
    await expect(page.getByRole('dialog').filter({ hasText: 'כלי חדש' })).toBeVisible();
  });

  test('a tool save refreshes the visible catalog', async ({ page }) => {
    await page.goto('/tools');
    await page.getByRole('button', { name: 'כלי חדש' }).click();
    const dialog = page.getByRole('dialog').filter({ hasText: 'כלי חדש' });
    const nameInput = dialog.locator('#name');
    await nameInput.click();
    await nameInput.pressSequentially('כלי שנשמר');
    await dialog.getByRole('button', { name: 'שמור כלי' }).click();

    await expect(dialog).toBeHidden();
    await expect(page.getByRole('heading', { name: 'כלי שנשמר' })).toBeVisible();
  });

  test('dishes can be searched and their editor is reachable', async ({ page }) => {
    await page.goto('/dishes');
    await expect(page.getByRole('heading', { name: 'ניהול מנות' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'סלט בדיקה' })).toBeVisible();

    await page.getByRole('textbox', { name: 'חיפוש מנה...' }).fill('לא קיים');
    await expect(page.getByRole('heading', { name: 'סלט בדיקה' })).not.toBeVisible();
    await page.getByRole('button', { name: 'ניקוי סינונים' }).click();
    await expect(page.getByRole('heading', { name: 'סלט בדיקה' })).toBeVisible();

    await page.getByRole('button', { name: 'מנה חדשה' }).click();
    await expect(page.getByRole('dialog').filter({ hasText: 'מנה חדשה' })).toBeVisible();
  });

  test('menus can be searched, inspected, and opened for creation', async ({ page }) => {
    await page.goto('/menus');
    await expect(page.getByRole('heading', { name: 'תפריטים' })).toBeVisible();
    await expect(page.getByText('תפריט בדיקה', { exact: true })).toBeVisible();

    await page.getByRole('textbox', { name: 'חיפוש תפריט...' }).fill('לא קיים');
    await expect(page.getByText('אין תפריטים להצגה')).toBeVisible();
    await page.getByRole('textbox', { name: 'חיפוש תפריט...' }).fill('תפריט');
    await page.getByText('תפריט בדיקה', { exact: true }).click();
    await expect(page.getByRole('dialog')).toBeVisible();

    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: 'תפריט חדש' }).click();
    await expect(page.getByRole('dialog').filter({ hasText: 'תפריט חדש' })).toBeVisible();
  });
});

test.describe('Workspace pages', () => {
  test.beforeEach(async ({ page }) => {
    await mockManagementApi(page);
  });

  test('dashboard renders profitability metrics from its API response', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'לוח בקרה - רווחיות' })).toBeVisible();
    await expect(page.getByText('הכנסות', { exact: true })).toBeVisible();
    await expect(page.getByText('30 ימים אחרונים', { exact: true })).toBeVisible();
  });

  test('settings and backup workspaces expose their primary controls', async ({ page }) => {
    await page.goto('/settings');
    await expect(page.getByRole('heading', { name: 'הגדרות מערכת' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'שמור הגדרות' })).toBeVisible();

    await page.goto('/backup');
    await expect(page.getByRole('heading', { name: 'גיבוי נתונים' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'הורד גיבוי' })).toBeVisible();
  });
});
