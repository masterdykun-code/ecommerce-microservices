import { test, expect } from '@playwright/test';

// This catalog is local to each browser context; no real product is created or edited.
const products = Array.from({ length: 25 }, (_, index) => ({
  id: 1001 + index,
  name: `Bộ gốm Mộc ${String(index + 1).padStart(2, '0')}`,
  price: `${(25 - index) * 1000}.00`,
  stock: 10,
  category: index % 2 ? 'Đồ dùng hằng ngày' : 'Góc làm việc',
  image_url: '/images/mug.jpg',
  description: 'Gốm dùng mỗi ngày.',
  created_at: '2026-11-17T00:00:00Z',
}));
async function mockCatalog(page, catalog = products) {
  await page.route('**/products?**', (route) => route.fulfill({ json: catalog }));
  await page.goto('/');
  await expect(page.locator('.product-card')).toHaveCount(8);
}

test('catalog expands 8 at a time, keeps previous items and resets on filters and sorting', async ({
  page,
}) => {
  await mockCatalog(page);
  const cards = page.locator('.product-card'),
    count = page.locator('.catalog-pagination [role="status"]');
  const firstNames = await cards.locator('h3').allTextContents();
  await expect(count).toHaveText('Đang hiển thị 1–8 / 25 sản phẩm');
  for (const size of [16, 24, 25]) {
    await page
      .locator('.catalog-pagination')
      .getByRole('button', { name: /Xem thêm/ })
      .click();
    await expect(cards).toHaveCount(size);
    expect((await cards.locator('h3').allTextContents()).slice(0, 8)).toEqual(firstNames);
  }
  expect(new Set(await cards.locator('h3').allTextContents()).size).toBe(25);
  await expect(page.locator('.catalog-pagination button')).toHaveCount(0);
  await page.getByRole('button', { name: 'Góc làm việc', exact: true }).click();
  await expect(cards).toHaveCount(8);
  await expect(count).toHaveText('Đang hiển thị 1–8 / 13 sản phẩm');
  await page
    .locator('.catalog-pagination')
    .getByRole('button', { name: 'Xem thêm 5 sản phẩm', exact: true })
    .click();
  await expect(cards).toHaveCount(13);
  await page.getByLabel('Sắp xếp sản phẩm').selectOption('price-up');
  await expect(cards).toHaveCount(8);
  await expect(cards.first().locator('h3')).toHaveText('Bộ gốm Mộc 25');
  await page.getByRole('button', { name: 'Tất cả', exact: true }).click();
  await expect(cards).toHaveCount(8);
  await expect(count).toHaveText('Đang hiển thị 1–8 / 25 sản phẩm');
  await page.screenshot({ path: '../.tools/catalog-eight-products.png', fullPage: true });
});

test('name dropdown matches unaccented Vietnamese, expands by 8 and opens the filtered grid', async ({
  page,
}) => {
  await mockCatalog(page);
  const input = page.getByRole('combobox', { name: 'Tìm sản phẩm', exact: true });
  const list = page.getByRole('listbox', { name: 'Sản phẩm gợi ý' });
  await input.fill('  BO   GOM  ');
  await expect(list.getByRole('option')).toHaveCount(8);
  await expect(input).toHaveAttribute('aria-expanded', 'true');
  for (const size of [16, 24, 25]) {
    await page
      .locator('.search-suggestions')
      .getByRole('button', { name: /Xem thêm/ })
      .click();
    await expect(list.getByRole('option')).toHaveCount(size);
  }
  await expect(page.locator('.search-suggestions-more')).toHaveCount(0);
  await page.getByRole('link', { name: 'Xem kết quả tìm kiếm', exact: true }).click();
  await expect(input).toHaveAttribute('aria-expanded', 'false');
  await expect(page.locator('.product-card')).toHaveCount(8);
  await expect(page.locator('.catalog-pagination [role="status"]')).toHaveText(
    'Đang hiển thị 1–8 / 25 sản phẩm',
  );
  await page
    .locator('.catalog-pagination')
    .getByRole('button', { name: /Xem thêm/ })
    .click();
  await expect(page.locator('.product-card')).toHaveCount(16);
  await input.fill('Mộc 25');
  await input.press('Enter');
  await expect(page.locator('.product-card')).toHaveCount(1);
  await expect(page.locator('.product-card h3')).toHaveText('Bộ gốm Mộc 25');
  await expect(page.locator('.catalog-pagination button')).toHaveCount(0);
  await input.fill('zz-khong-ton-tai');
  await expect(page.locator('.search-suggestions')).toContainText('Chưa có sản phẩm khớp tên');
  await expect(list.getByRole('option')).toHaveCount(0);
  await input.press('Escape');
  await expect(list).toHaveCount(0);
  await input.fill('Bộ gốm');
  await expect(list.getByRole('option')).toHaveCount(8);
  await page.locator('main h1').click();
  await expect(list).toHaveCount(0);
});

test('sticky header and name suggestions remain usable when scrolled on desktop and mobile', async ({
  page,
}) => {
  await page.goto('/');
  await expect(page.locator('.product-card')).toHaveCount(8);
  const input = page.getByRole('combobox', { name: 'Tìm sản phẩm', exact: true });
  await input.fill('coc');
  await expect(page.getByRole('option', { name: 'Cốc gốm Lặng', exact: true })).toBeVisible();
  await input.press('ArrowDown');
  await expect(page.getByRole('option', { name: 'Cốc gốm Lặng', exact: true })).toHaveAttribute(
    'aria-selected',
    'true',
  );
  await input.press('Enter');
  await expect(page.getByRole('heading', { name: 'Cốc gốm Lặng', exact: true })).toBeVisible();
  await page.goto('/');
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await page.evaluate(() => window.scrollTo({ top: 900, behavior: 'instant' }));
    await expect
      .poll(() =>
        page
          .locator('.site-header')
          .evaluate((element) => Math.round(element.getBoundingClientRect().top)),
      )
      .toBe(0);
    expect(await page.evaluate(() => scrollY)).toBeGreaterThan(300);
    await expect(page.getByRole('button', { name: /Giỏ hàng,/ })).toBeInViewport();
    await input.click();
    await input.fill('sổ');
    await expect(page.getByRole('option', { name: 'Sổ tay Bản', exact: true })).toBeInViewport();
    const logo = await page.locator('.site-header .brand').boundingBox();
    expect(logo.y).toBeGreaterThanOrEqual(0);
    await expect(page.locator('.site-header .brand')).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
    await page.screenshot({ path: `../.tools/search-sticky-${width}.png` });
    await input.press('Escape');
  }
});

test('catalog ignores old page URLs and offers only incremental load more', async ({ page }) => {
  await mockCatalog(page);
  await page.goto('/?trang=3#san-pham');
  await expect(page.locator('.product-card')).toHaveCount(8);
  await expect(page.locator('.product-card h3').first()).toHaveText('Bộ gốm Mộc 01');
  await expect(page.getByRole('navigation', { name: 'Phân trang sản phẩm' })).toHaveCount(0);
  await page
    .locator('.catalog-pagination')
    .getByRole('button', { name: /Xem thêm/ })
    .click();
  await expect(page.locator('.product-card')).toHaveCount(16);
  await expect(page.locator('.catalog-pagination [role="status"]')).toHaveText(
    'Đang hiển thị 1–16 / 25 sản phẩm',
  );
});
