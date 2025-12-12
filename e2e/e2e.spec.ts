import fs from 'fs';
import os from 'os';
import path from 'path';
import { test, expect } from '@playwright/test';

const tinyPngBase64 =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO1o6n8AAAAASUVORK5CYII=';

function writeTinyPng(tempName: string) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'arc-e2e-'));
  const filePath = path.join(dir, tempName);
  fs.writeFileSync(filePath, Buffer.from(tinyPngBase64, 'base64'));
  return filePath;
}

test.describe('ARC Builder end-to-end', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      // Force planner fallback for deterministic tests
      (window as any).__SDXL_DISABLED__ = true;
    });
  });

  test('planner fallback, selection, guides, and export stay under limit', async ({ page }) => {
    const packPath = writeTinyPng('pack.png');
    const logoPath = writeTinyPng('logo.png');

    await page.goto('http://localhost:5173');

    const fileInputs = page.locator('input[type="file"]');
    await fileInputs.nth(0).setInputFiles(packPath);
    await fileInputs.nth(1).setInputFiles(logoPath);

    await page.getByRole('button', { name: /generate layouts/i }).click();

    const thumbs = page.locator('img[alt="thumb"]');
    await thumbs.first().waitFor({ timeout: 25000 });
    const thumbCount = await thumbs.count();
    expect(thumbCount).toBeGreaterThanOrEqual(5);
    expect(thumbCount).toBeLessThanOrEqual(10);

    await expect(page.locator('text=Score:')).toBeVisible();

    const firstCard = page.locator('button:has(img[alt="thumb"])').first();
    await firstCard.click();
    await expect(page.locator('canvas').first()).toBeVisible();
    const cls = await firstCard.getAttribute('class');
    expect(cls || '').toContain('border-accent');

    await expect(page.locator('text=Safe margins')).toBeVisible();

    const exportResponse = page.waitForResponse((resp) => resp.url().includes('/api/export') && resp.request().method() === 'POST');
    await page.getByRole('button', { name: /export png|export png\/jpeg/i }).click();
    const resp = await exportResponse;
    const buf = await resp.body();
    expect(buf.byteLength).toBeLessThan(500_000);

    // Planner flag should still yield candidates
    expect(await thumbs.count()).toBeGreaterThanOrEqual(5);
  });
});
