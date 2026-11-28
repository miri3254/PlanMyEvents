import { test, expect } from '@playwright/test';

test('primary navigation opens the events workspace', async ({ page }) => {
  await page.route(/\/api\/events(?:\?.*)?$/, async route => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [], total: 0, skip: 0, limit: 100 })
    });
  });

  await page.goto('/');
  await page.getByRole('link', { name: /אירועים/ }).click();

  await expect(page).toHaveURL(/\/events$/);
  await expect(page.getByRole('heading', { name: 'אירועים' })).toBeVisible();
});
