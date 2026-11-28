import { expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
export function mailCode(email) {
  try {
    return (
      readFileSync(process.env.AUTH_TESTMAILBOX, 'utf8')
        .trim()
        .split('\n')
        .map((line) => JSON.parse(line))
        .filter((message) => message.email === email)
        .at(-1)?.code || null
    );
  } catch {
    return null;
  }
}

export const password = 'Storefront-test-password-123';
const phones = new WeakMap();
let phoneSequence = Date.now() % 10000000;
export function nextPhone(prefix = '090') {
  return prefix + String(phoneSequence++ % 10000000).padStart(7, '0');
}
export function testPhone(page) {
  if (!phones.has(page)) phones.set(page, nextPhone());
  return phones.get(page);
}

export async function register(page) {
  const email = `shop-${crypto.randomUUID()}@example.com`;
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
  await dialog.getByLabel('Email', { exact: true }).fill(email);
  await dialog.getByLabel('Mật khẩu', { exact: true }).fill(password);
  await dialog.getByRole('button', { name: 'Tạo tài khoản', exact: true }).last().click();
  await expect(dialog.getByLabel('Mã xác nhận', { exact: true })).toBeVisible();
  await expect.poll(() => mailCode(email)).not.toBeNull();
  await dialog.getByLabel('Mã xác nhận', { exact: true }).fill(mailCode(email));
  await dialog.getByRole('button', { name: 'Xác thực email', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  const login = await page.request.post('/auth/login', { data: { email, password } });
  expect(login.status()).toBe(200);
  const { access_token } = await login.json();
  return { Authorization: `Bearer ${access_token}` };
}
export async function startCheckout(page, product = 'Cốc gốm Lặng') {
  await page.getByRole('button', { name: `Thêm ${product} vào giỏ`, exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm', exact: true }).click();
  await page.getByLabel('Họ tên người nhận', { exact: true }).fill('Nguyen Van A');
  await page.getByLabel('Số điện thoại', { exact: true }).fill(testPhone(page));
  await page.getByLabel('Địa chỉ nhận hàng', { exact: true }).fill('123 Nguyen Trai');
  await page.getByLabel('Tỉnh / Thành phố', { exact: true }).fill('Ho Chi Minh');
  await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Thanh toán thử nghiệm');
}
export async function adminSession(page, tab = 'overview') {
  await page.goto('/quan-ly?tab=' + tab);
  await page.locator('header').getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Email', { exact: true }).fill('admin@example.com');
  await dialog.getByLabel('Mật khẩu', { exact: true }).fill('Integration-admin-password-123');
  await dialog.getByRole('button', { name: 'Đăng nhập', exact: true }).last().click();
  await expect(dialog).not.toBeVisible();
  const login = await page.request.post('/auth/login', {
    data: { email: 'admin@example.com', password: 'Integration-admin-password-123' },
  });
  return { Authorization: 'Bearer ' + (await login.json()).access_token };
}
export async function applyCode(page, code) {
  await page.getByRole('button', { name: 'Thêm Cốc gốm Lặng vào giỏ', exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm', exact: true }).click();
  await page.getByLabel('Mã giảm giá', { exact: true }).fill(code);
  await page.getByRole('button', { name: 'Áp dụng', exact: true }).click();
}
export async function fulfillOrder(page, headers, orderId) {
  let previous = 'UNFULFILLED';
  for (const status of ['PACKING', 'SHIPPED', 'DELIVERED']) {
    const response = await page.request.patch(`/orders/admin/${orderId}/fulfillment`, {
      headers,
      data: {
        expected_status: previous,
        status,
        ...(status === 'SHIPPED'
          ? { courier: 'Test carrier', tracking_number: 'BROWSER-' + orderId.slice(0, 8) }
          : {}),
      },
    });
    expect(response.status()).toBe(200);
    previous = status;
  }
}
