import { test, expect } from '@playwright/test';
import { adminSession, password, register } from './helpers/shop';

test('admin customer management filters orders and revokes sessions', async ({ page, browser }) => {
  const admin = await browser.newPage();
  try {
    const adminHeaders = await adminSession(admin, 'customers');
    await page.goto('/');
    const customerHeaders = await register(page);
    const customer = await (
      await page.request.get('/auth/me', { headers: customerHeaders })
    ).json();
    const products = await (await page.request.get('/products?limit=1')).json();
    const cart = await page.request.put(`/cart/items/${products[0].id}`, {
      headers: customerHeaders,
      data: { quantity: 1 },
    });
    expect(cart.status()).toBe(200);
    const checkout = await page.request.post('/orders/checkout', {
      headers: { ...customerHeaders, 'Idempotency-Key': crypto.randomUUID() },
      data: {},
    });
    expect(checkout.status()).toBe(201);
    const order = await checkout.json();
    const otherCheckout = await admin.request.put(`/cart/items/${products[0].id}`, {
      headers: adminHeaders,
      data: { quantity: 1 },
    });
    expect(otherCheckout.status()).toBe(200);
    const unrelated = await admin.request.post('/orders/checkout', {
      headers: { ...adminHeaders, 'Idempotency-Key': crypto.randomUUID() },
      data: {},
    });
    expect(unrelated.status()).toBe(201);
    const otherOrder = await unrelated.json();

    await admin.getByRole('heading', { name: 'Khách hàng' }).waitFor();
    await admin.getByRole('textbox', { name: 'Tìm khách hàng' }).fill(customer.email);
    await admin.getByRole('button', { name: 'Tìm', exact: true }).click();
    const row = admin.getByRole('row').filter({ hasText: customer.email });
    await expect(row).toContainText('Email đã xác thực');
    await row.getByRole('link', { name: 'Xem đơn' }).click();
    await expect(admin).toHaveURL(new RegExp('customer_id=' + customer.id));
    await expect(
      admin.getByText('#' + order.id.slice(0, 8).toUpperCase(), { exact: true }),
    ).toBeVisible();
    await expect(
      admin.getByText('#' + otherOrder.id.slice(0, 8).toUpperCase(), { exact: true }),
    ).toHaveCount(0);
    await admin.getByRole('link', { name: 'Về danh sách khách hàng' }).click();

    await row.getByRole('button', { name: 'Khóa', exact: true }).click();
    const dialog = admin.getByRole('dialog');
    await dialog.getByLabel('Lý do thao tác').fill('Đang xác minh yêu cầu hỗ trợ.');
    await dialog.getByRole('button', { name: 'Khóa tài khoản', exact: true }).click();
    await expect(row).toContainText('Đã khóa');
    expect((await page.request.get('/orders', { headers: customerHeaders })).status()).toBe(401);
    await row.getByRole('link', { name: 'Xem đơn' }).click();
    await expect(
      admin.getByText('#' + order.id.slice(0, 8).toUpperCase(), { exact: true }),
    ).toBeVisible();
    await admin.getByRole('link', { name: 'Về danh sách khách hàng' }).click();
    await row.getByRole('button', { name: 'Mở khóa', exact: true }).click();
    await dialog.getByLabel('Lý do thao tác').fill('Đã hoàn tất xác minh tài khoản.');
    await dialog.getByRole('button', { name: 'Mở khóa tài khoản', exact: true }).click();
    await expect(row).toContainText('Đang hoạt động');
    expect((await page.request.get('/orders', { headers: customerHeaders })).status()).toBe(401);
    const login = await page.request.post('/auth/login', {
      data: { email: customer.email, password },
    });
    expect(login.status()).toBe(200);

    await admin.getByRole('button', { name: 'Nhật ký', exact: true }).click();
    await expect(admin.getByText('Đang xác minh yêu cầu hỗ trợ.', { exact: false })).toBeVisible();
    await expect(
      admin.getByText('Đã hoàn tất xác minh tài khoản.', { exact: false }),
    ).toBeVisible();
  } finally {
    await admin.close();
  }
});
