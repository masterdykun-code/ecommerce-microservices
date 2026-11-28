import { test, expect } from '@playwright/test';

const cardNames = (page) => page.locator('main .product-line h3');
const sidebar = (page) => page.locator('.catalog-sidebar');
async function choose(option) {
  await option.click();
  await expect(option).toBeChecked();
}

async function apiProducts(page) {
  const response = await page.request.get('/products?limit=100');
  expect(response.status()).toBe(200);
  return response.json();
}

test('dedicated catalog combines filters and keeps URL history', async ({ page }) => {
  await page.goto('/san-pham');
  const products = await apiProducts(page);
  await expect(page.locator('.product-card')).toHaveCount(8);
  await choose(sidebar(page).getByRole('checkbox', { name: /Góc làm việc/ }));
  await choose(sidebar(page).getByRole('checkbox', { name: /Đồ dùng hằng ngày/ }));
  await sidebar(page).getByLabel('Từ (₫)', { exact: true }).fill('0');
  await sidebar(page).getByLabel('Đến (₫)', { exact: true }).fill('500000');
  await sidebar(page).getByRole('button', { name: 'Áp dụng giá', exact: true }).click();
  await choose(sidebar(page).getByRole('radio', { name: 'Còn hàng', exact: true }));
  const expected = products.filter(
    (product) =>
      ['Góc làm việc', 'Đồ dùng hằng ngày'].includes(product.category) &&
      Number(product.price) <= 500000 &&
      product.stock > 0,
  );
  await expect(cardNames(page)).toHaveText(expected.slice(0, 8).map((product) => product.name));
  let url = new URL(page.url());
  expect(url.searchParams.getAll('danh-muc')).toEqual(['Góc làm việc', 'Đồ dùng hằng ngày']);
  expect(url.searchParams.get('gia-tu')).toBe('0');
  expect(url.searchParams.get('gia-den')).toBe('500000');
  expect(url.searchParams.get('ton-kho')).toBe('con-hang');
  await page.getByLabel('Sắp xếp danh sách sản phẩm').selectOption('price-up');
  const sorted = [...expected].sort((a, b) => Number(a.price) - Number(b.price) || a.id - b.id);
  await expect(cardNames(page)).toHaveText(sorted.slice(0, 8).map((product) => product.name));
  await page.reload();
  await expect(cardNames(page)).toHaveText(sorted.slice(0, 8).map((product) => product.name));
  await expect(sidebar(page).getByLabel('Từ (₫)', { exact: true })).toHaveValue('0');
  await page.goBack();
  await expect(page.getByLabel('Sắp xếp danh sách sản phẩm')).toHaveValue('selected');
  await page.goForward();
  await expect(page.getByLabel('Sắp xếp danh sách sản phẩm')).toHaveValue('price-up');
  await page.getByRole('button', { name: 'Bỏ lọc Đồ dùng hằng ngày', exact: true }).click();
  await expect(cardNames(page)).toHaveText(
    sorted
      .filter((product) => product.category === 'Góc làm việc')
      .slice(0, 8)
      .map((product) => product.name),
  );
  expect(new URL(page.url()).searchParams.get('gia-den')).toBe('500000');
  await sidebar(page).getByRole('button', { name: 'Xóa tất cả', exact: true }).click();
  await expect(page.locator('.product-card')).toHaveCount(8);
  expect(new URL(page.url()).searchParams.has('danh-muc')).toBe(false);
  await page.getByLabel('Tìm sản phẩm', { exact: true }).fill('so tay');
  await page.getByLabel('Tìm sản phẩm', { exact: true }).press('Enter');
  await expect(page).toHaveURL(/\/san-pham\?tim=so\+tay$/);
  await expect(cardNames(page)).toHaveText(['Sổ tay Bản']);
});

test('mobile price validation preserves applied filters and drawer commits drafts on view results', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Mở menu', exact: true }).click();
  await page
    .getByRole('navigation', { name: 'Điều hướng chính' })
    .getByRole('link', { name: 'Sản phẩm', exact: true })
    .click();
  await expect(page).toHaveURL(/\/san-pham$/);
  await page.getByRole('button', { name: 'Bộ lọc', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Lọc sản phẩm' });
  await choose(dialog.getByRole('checkbox', { name: /Đồ dùng hằng ngày/ }));
  await dialog.getByLabel('Từ (₫)', { exact: true }).fill('500000');
  await dialog.getByLabel('Đến (₫)', { exact: true }).fill('100000');
  await dialog.getByRole('button', { name: 'Áp dụng giá', exact: true }).click();
  await expect(dialog.getByRole('alert')).toContainText('Giá thấp nhất không được lớn hơn');
  expect(new URL(page.url()).searchParams.has('gia-tu')).toBe(false);
  await dialog.getByRole('button', { name: 'Xem kết quả', exact: true }).click();
  await expect(dialog).toBeVisible();
  await choose(dialog.getByRole('radio', { name: 'Tất cả mức giá', exact: true }));
  await expect(dialog.getByLabel('Từ (₫)', { exact: true })).toHaveValue('');
  await dialog.getByLabel('Đến (₫)', { exact: true }).fill('200000');
  await dialog.getByRole('button', { name: 'Xem kết quả', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  expect(new URL(page.url()).searchParams.get('gia-den')).toBe('200000');
  await expect(cardNames(page)).toHaveText(['Cốc gốm Lặng']);
  await page.reload();
  await expect(cardNames(page)).toHaveText(['Cốc gốm Lặng']);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole('button', { name: 'Bộ lọc', exact: true }).click();
  await dialog.getByLabel('Từ (₫)', { exact: true }).fill('1');
  await dialog.getByLabel('Đến (₫)', { exact: true }).fill('2');
  await dialog.getByRole('button', { name: 'Xem kết quả', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Chưa có món đồ phù hợp.', exact: true }),
  ).toBeVisible();
  await page
    .locator('.catalog-active-filters')
    .getByRole('button', { name: 'Xóa bộ lọc', exact: true })
    .click();
  await expect(page.locator('.product-card')).toHaveCount(8);
});

test('dedicated listing expands eight at a time without changing the live catalog', async ({
  page,
}) => {
  await page.goto('/san-pham');
  const source = await apiProducts(page);
  const catalog = Array.from({ length: 25 }, (_, index) => ({
    ...source[index % source.length],
    id: 10000 + index,
    name: `Món đồ thử ${index + 1}`,
  }));
  await page.route('**/products?**', (route) => route.fulfill({ json: catalog }));
  await page.goto('/san-pham');
  const cards = page.locator('.product-card');
  await expect(cards).toHaveCount(8);
  const initial = await cardNames(page).allTextContents();
  for (const count of [16, 24, 25]) {
    await page
      .locator('.catalog-pagination')
      .getByRole('button', { name: /Xem thêm/ })
      .click();
    await expect(cards).toHaveCount(count);
    expect((await cardNames(page).allTextContents()).slice(0, 8)).toEqual(initial);
  }
  expect(new Set(await cardNames(page).allTextContents()).size).toBe(25);
  await expect(page.locator('.catalog-pagination button')).toHaveCount(0);
  await page.getByLabel('Sắp xếp danh sách sản phẩm').selectOption('price-up');
  await expect(cards).toHaveCount(8);
});
