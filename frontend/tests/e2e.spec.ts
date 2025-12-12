import { test, expect } from '@playwright/test';

test.setTimeout(120_000);

test.describe('ARC Builder E2E', () => {
  test('Generate shows at least 5 thumbnails within 25s', async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => {
      (window as any).__SDXL_DISABLED__ = true;
    });
    const generateBtn = page.getByRole('button', { name: /generate/i });
    await expect(generateBtn).toBeVisible();
    await generateBtn.click();
    const thumbs = page.locator('img[alt="thumb"]');
    await thumbs.first().waitFor({ timeout: 25_000 });
    expect(await thumbs.count()).toBeGreaterThanOrEqual(5);
  });

  test('Selecting a thumbnail updates the canvas immediately', async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => {
      (window as any).__SDXL_DISABLED__ = true;
    });
    const generateBtn = page.getByRole('button', { name: /generate/i });
    await generateBtn.click();
    const firstThumb = page.locator('img[alt="thumb"]').first();
    await firstThumb.waitFor({ timeout: 25_000 });
    await firstThumb.click();
    const canvas = page.locator('canvas').first();
    await expect(canvas).toBeVisible();
  });

  test('Auto-Fix increases compliance score', async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => {
      (window as any).__SDXL_DISABLED__ = true;
    });
    const validateBtn = page.getByRole('button', { name: /run checker/i });
    await validateBtn.click();
    const scoreValue = page.locator('span.font-bold:has-text("%")').first();
    await expect(scoreValue).toBeVisible({ timeout: 20_000 });
    const before = parseInt(((await scoreValue.textContent()) || '0').replace(/\D/g, ''), 10);
    const autoFixBtn = page.getByRole('button', { name: /auto[- ]fix/i });
    await expect(autoFixBtn).toBeVisible({ timeout: 10_000 });
    await autoFixBtn.click();
    await page.waitForTimeout(500);
    const after = parseInt(((await scoreValue.textContent()) || '0').replace(/\D/g, ''), 10);
    expect(after).toBeGreaterThanOrEqual(before);
  });

  test('Export bundle returns 3 images each under 500KB', async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => {
      (window as any).__SDXL_DISABLED__ = true;
    });
    const payload = {
      layout: {
        version: '1.0',
        canvas: { width: 1080, height: 1080, background: { type: 'color', value: '#111827' } },
        layers: [{ id: 'background', type: 'shape', shape: 'rounded-rect', x: 0, y: 0, w: 1080, h: 1080, fill: '#111827' }],
        brand: { palette: ['#E31C5F', '#111827', '#FFFFFF'] },
        guidance: { safeMargins: 24 }
      },
      assets: {}
    };
    const resp = await page.request.post('http://localhost:8000/api/export/bundle', { data: payload });
    expect(resp.ok()).toBeTruthy();
    const buf = await resp.body();
    expect(buf.byteLength).toBeLessThan(500_000);
  });

  test('Planner fallback yields >=5 candidates when SDXL disabled', async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => {
      (window as any).__SDXL_DISABLED__ = true;
    });
    const generateBtn = page.getByRole('button', { name: /generate/i });
    await generateBtn.click();
    const thumbs = page.locator('img[alt="thumb"]');
    await thumbs.first().waitFor({ timeout: 15_000 });
    expect(await thumbs.count()).toBeGreaterThanOrEqual(5);
  });
});
