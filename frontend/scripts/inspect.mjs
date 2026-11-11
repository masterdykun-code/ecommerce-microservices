import { chromium } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const out = fileURLToPath(new URL('../../.tools/frontend-preview/', import.meta.url));
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ channel: 'msedge', headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  page.on('pageerror', e => console.error('PAGE ERROR:', e.message));
  await page.goto(process.env.FRONTEND_URL || 'http://127.0.0.1:5173');
  await page.locator('.product-card').first().waitFor();
  await page.evaluate(() => document.fonts.ready);
  await page.locator('.product-photo img').evaluateAll(images => images.forEach(image => image.loading = 'eager'));
  await page.evaluate(() => Promise.all([...document.images].map(image => image.decode().catch(() => {}))));
  await page.screenshot({ path: `${out}/desktop.png`, fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: `${out}/mobile.png`, fullPage: true });
  console.log(JSON.stringify({ title: await page.title(), cards: await page.locator('.product-card').count(), overflow: await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), screenshots: out }));
} finally { await browser.close(); }
