import { test, expect } from '@playwright/test';

const password = 'Storefront-test-password-123';
async function register(page) {
  const email = `shop-${crypto.randomUUID()}@example.com`;
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
  await dialog.getByLabel('Email', { exact: true }).fill(email);
  await dialog.getByLabel('Mật khẩu', { exact: true }).fill(password);
  await dialog.getByRole('button', { name: 'Tạo tài khoản', exact: true }).last().click();
  await expect(dialog).not.toBeVisible();
  const login = await page.request.post('/auth/login', { data: { email, password } });
  expect(login.status()).toBe(200);
  const { access_token } = await login.json();
  return { Authorization: `Bearer ${access_token}` };
}
async function startCheckout(page, product = 'Cốc gốm Lặng') {
  await page.getByRole('button', { name: `Thêm ${product} vào giỏ`, exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm', exact: true }).click();
  await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Thanh toán thử nghiệm');
}
test('catalog filtering, sorting, detail and mobile navigation', async ({ page }) => {
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.locator('.product-card')).toHaveCount(8);
  await page.getByRole('button', { name: 'Góc làm việc', exact: true }).click();
  await expect(page.locator('.product-card')).toHaveCount(2);
  await page.getByLabel('Tìm sản phẩm').fill('sổ');
  await page.getByLabel('Tìm sản phẩm').press('Enter');
  await expect(page.locator('.product-card')).toHaveCount(1);
  await page.getByRole('link', { name: 'Sổ tay Bản', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Sổ tay Bản', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Sổ tay Bản', exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Mở menu' }).click();
  await expect(page.getByRole('navigation').getByRole('link', { name: 'Chuyện của Mộc' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});
test('signup, cart, paid order, repeated payment and verified review', async ({ page }) => {
  await page.goto('/'); const headers = await register(page);
  const before = (await (await page.request.get('/products?search=Cốc')).json())[0];
  await startCheckout(page);
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Món đồ đã có chủ mới.');
  const orders = await (await page.request.get('/orders', { headers })).json();
  expect(orders).toHaveLength(1); const order = orders[0];
  expect(order.status).toBe('PAID'); expect(order.payment_status).toBe('SUCCEEDED');
  expect(order.total_amount).toBe('185000.00');
  const replay = await page.request.post(`/orders/${order.id}/pay`, { headers, data: { outcome: 'success' } });
  expect((await replay.json()).payment_id).toBe(order.payment_id);
  const after = await (await page.request.get(`/products/${before.id}`)).json();
  expect(after.stock).toBe(before.stock - 1);
  await page.getByRole('link', { name: 'Xem đơn hàng', exact: true }).click();
  await expect(page.locator('.order-card')).toContainText('Đã thanh toán');
  await page.getByRole('link', { name: 'Viết đánh giá' }).click();
  await page.getByLabel('Lời chia sẻ', { exact: false }).fill('Cốc vừa tay, giao diện mua hàng dễ dùng.');
  await page.getByRole('button', { name: 'Gửi đánh giá' }).click();
  await expect(page.locator('.review-item')).toContainText('Cốc vừa tay');
  const reviews = await (await page.request.get(`/reviews?product_id=${before.id}`)).json();
  expect(reviews[0].verified_purchase).toBe(true);
});
test('HTTP 200 with failed payment displays failure and restores stock', async ({ page }) => {
  await page.goto('/'); const headers = await register(page);
  const before = (await (await page.request.get('/products?search=Đèn')).json())[0];
  await startCheckout(page, 'Đèn bàn Noma');
  await page.getByRole('radio', { name: 'Thất bại', exact: true }).check();
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Chưa hoàn tất thanh toán.');
  await expect(page.getByRole('dialog')).not.toContainText('Món đồ đã có chủ mới.');
  const orders = await (await page.request.get('/orders', { headers })).json();
  expect(orders[0].status).toBe('PAYMENT_FAILED'); expect(orders[0].payment_status).toBe('FAILED');
  expect((await (await page.request.get(`/products/${before.id}`)).json()).stock).toBe(before.stock);
});
test('a lost checkout response retries the same operation without a second reservation', async ({ page }) => {
  await page.goto('/'); const headers = await register(page);
  await page.getByRole('button', { name: 'Thêm Balo vải Gọn vào giỏ', exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm' }).click();
  const keys = [];
  await page.route('**/orders/checkout', async route => {
    keys.push(route.request().headers()['idempotency-key']);
    const result = await route.fetch(); expect(result.status()).toBe(201);
    await route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"Service unavailable"}' });
  }, { times: 1 });
  await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  page.on('request', request => { if (request.url().endsWith('/orders/checkout')) keys.push(request.headers()['idempotency-key']); });
  await page.getByRole('button', { name: 'Thử xác nhận lại đơn', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Thanh toán thử nghiệm');
  expect(keys).toHaveLength(2); expect(keys[0]).toBe(keys[1]);
  const orders = await (await page.request.get('/orders', { headers })).json();
  expect(orders).toHaveLength(1); expect(orders[0].status).toBe('PENDING_PAYMENT');
  const result = await page.request.post(`/orders/${orders[0].id}/cancel`, { headers });
  expect((await result.json()).status).toBe('CANCELLED');
});
test('offline catalog is clearly marked and sample purchases are disabled', async ({ page }) => {
  await page.route('**/products?**', route => route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"Unavailable"}' }));
  await page.goto('/');
  await expect(page.locator('.sample-note')).toContainText('bộ sưu tập mẫu');
  await expect(page.getByRole('button', { name: 'Thêm Cốc gốm Lặng vào giỏ' })).toBeDisabled();
  await page.getByRole('link', { name: 'Cốc gốm Lặng', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Chưa mở bán', exact: true })).toBeDisabled();
});

test('stock disappearing before checkout keeps the cart and creates no order', async ({ page }) => {
  await page.goto('/'); const headers = await register(page);
  await page.getByRole('button', { name: 'Thêm Sổ tay Bản vào giỏ', exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  const admin = await page.request.post('/auth/login', { data: { email: 'admin@example.com', password: 'Integration-admin-password-123' } });
  const { access_token } = await admin.json();
  const product = (await (await page.request.get('/products?search=Sổ')).json())[0];
  const adminHeaders = { Authorization: `Bearer ${access_token}` };
  await page.request.patch(`/products/${product.id}/stock`, { headers: adminHeaders, data: { stock: 0 } });
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm' }).click();
  await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toBeVisible();
  expect(await (await page.request.get('/orders', { headers })).json()).toHaveLength(0);
  expect((await (await page.request.get('/cart', { headers })).json()).items).toHaveLength(1);
  await page.request.patch(`/products/${product.id}/stock`, { headers: adminHeaders, data: { stock: product.stock } });
});

test('admin creates, updates and deletes a product through the interface', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).first().click();
  const login = page.getByRole('dialog');
  await login.getByLabel('Email', { exact: true }).fill('admin@example.com');
  await login.getByLabel('Mật khẩu', { exact: true }).fill('Integration-admin-password-123');
  await login.getByRole('button', { name: 'Đăng nhập', exact: true }).last().click();
  await expect(login).not.toBeVisible();
  await page.locator('header').getByRole('button', { name: 'Tài khoản của bạn', exact: true }).click();
  await page.getByRole('link', { name: 'Quản lý sản phẩm', exact: true }).click();
  await page.getByRole('button', { name: 'Thêm sản phẩm', exact: true }).click();
  const form = page.getByRole('dialog');
  await form.getByLabel('Tên sản phẩm', { exact: true }).fill('Chậu gốm kiểm thử');
  await form.getByLabel('Giá bán (VND)', { exact: true }).fill('125000');
  await form.getByLabel('Tồn kho', { exact: true }).fill('3');
  await form.getByLabel('Ảnh sản phẩm', { exact: true }).fill('/images/mug.jpg');
  await form.getByRole('button', { name: 'Lưu sản phẩm', exact: true }).click();
  await expect(page.getByRole('row').filter({ hasText: 'Chậu gốm kiểm thử' })).toBeVisible();
  await page.getByRole('button', { name: 'Sửa Chậu gốm kiểm thử', exact: true }).click();
  await form.getByLabel('Tồn kho', { exact: true }).fill('0');
  await form.getByRole('button', { name: 'Lưu sản phẩm', exact: true }).click();
  await expect(page.getByRole('row').filter({ hasText: 'Chậu gốm kiểm thử' }).getByRole('cell', { name: '0', exact: true })).toBeVisible();
  const product = (await (await page.request.get('/products?search=Chậu')).json())[0];
  expect(product.stock).toBe(0); expect(product.price).toBe('125000.00');
  await page.goto(`/san-pham/${product.id}`);
  await expect(page.getByRole('button', { name: 'Thêm vào giỏ', exact: true })).toBeDisabled();
  await page.goto('/quan-ly');
  await page.getByRole('button', { name: 'Xóa Chậu gốm kiểm thử', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Xóa sản phẩm', exact: true }).click();
  await expect(page.getByRole('row').filter({ hasText: 'Chậu gốm kiểm thử' })).toHaveCount(0);
  expect((await page.request.get(`/products/${product.id}`)).status()).toBe(404);
});
