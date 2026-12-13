import { test, expect } from '@playwright/test';
import {
  mailCode,
  password,
  testPhone,
  nextPhone,
  register,
  startCheckout,
  adminSession,
  applyCode,
  fulfillOrder,
} from './helpers/shop';

test('catalog filtering, sorting, detail and mobile navigation', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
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
  await expect(
    page.getByRole('navigation').getByRole('link', { name: 'Chuyện của Mộc' }),
  ).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});
test('signup, cart, paid order, repeated payment and verified review', async ({ page }) => {
  await page.goto('/');
  const headers = await register(page);
  const before = (await (await page.request.get('/products?search=Cốc')).json())[0];
  await startCheckout(page);
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Món đồ đã có chủ mới.');
  const orders = await (await page.request.get('/orders', { headers })).json();
  expect(orders).toHaveLength(1);
  const order = orders[0];
  expect(order.status).toBe('PAID');
  expect(order.payment_status).toBe('SUCCEEDED');
  expect(order.shipping_fee).toBe('25000.00');
  expect(order.total_amount).toBe('210000.00');
  expect(order.cart_cleanup_status).toBe('APPLIED');
  expect((await (await page.request.get('/cart', { headers })).json()).items).toHaveLength(0);
  await expect(page.locator('.bag-count')).toHaveText('0');
  const replay = await page.request.post(`/orders/${order.id}/pay`, {
    headers,
    data: { outcome: 'success' },
  });
  expect((await replay.json()).payment_id).toBe(order.payment_id);
  const after = await (await page.request.get(`/products/${before.id}`)).json();
  expect(after.stock).toBe(before.stock - 1);
  await page.getByRole('link', { name: 'Xem đơn hàng', exact: true }).click();
  await expect(page.locator('.order-card')).toContainText('Đã thanh toán');
  await page.screenshot({ path: '../.tools/orders-awaiting-desktop.png', fullPage: true });
  const adminLogin = await page.request.post('/auth/login', {
    data: { email: 'admin@example.com', password: 'Integration-admin-password-123' },
  });
  await fulfillOrder(
    page,
    { Authorization: 'Bearer ' + (await adminLogin.json()).access_token },
    order.id,
  );
  await page.reload();
  await page.getByRole('link', { name: 'Viết đánh giá' }).click();
  const profile = await page.request.patch('/auth/me', {
    headers,
    data: { full_name: 'Nguyễn Minh An' },
  });
  expect(profile.status()).toBe(200);
  await page.reload();
  await page
    .getByLabel('Lời chia sẻ', { exact: false })
    .fill('Cốc vừa tay, giao diện mua hàng dễ dùng.');
  const upload = page.locator('input[type=file][aria-label="Ảnh đánh giá"]');
  await upload.setInputFiles(['public/images/mug.jpg', 'public/images/chair.jpg']);
  await page.getByRole('button', { name: 'Gỡ ảnh 2' }).click();
  await page.getByRole('button', { name: 'Gửi đánh giá' }).click();
  const card = page.locator('.review-item').filter({ hasText: 'Cốc vừa tay' });
  await expect(card).toContainText('Nguyễn Minh An');
  await expect(card.locator('.photo-strip img')).toHaveCount(1);
  await page.getByRole('button', { name: 'Sửa đánh giá' }).click();
  await upload.setInputFiles('public/images/tray.jpg');
  await page.getByRole('button', { name: 'Lưu thay đổi' }).click();
  await expect(card.locator('.photo-strip img')).toHaveCount(2);
  await page.setViewportSize({ width: 375, height: 812 });
  await card.getByRole('button', { name: 'Xem ảnh đánh giá 2' }).click();
  await expect
    .poll(() => page.locator('.photo-viewer img').evaluate((img) => img.naturalWidth))
    .toBeGreaterThan(0);
  await page.keyboard.press('Escape');
  await expect(page.locator('.photo-viewer')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const reviews = await (await page.request.get(`/reviews?product_id=${before.id}`)).json();
  expect(reviews.find((review) => review.comment.includes('Cốc vừa tay')).verified_purchase).toBe(
    true,
  );
  const saved = reviews.find((item) => item.comment?.includes('Cốc vừa tay'));
  expect(saved.customer_name).toBe('Nguyễn Minh An');
  const image = await page.request.get('/reviews/' + saved.id + '/images/' + saved.image_ids[1]);
  expect(image.headers()['content-type']).toBe('image/webp');
});
test('HTTP 200 with failed payment displays failure and restores stock', async ({ page }) => {
  await page.goto('/');
  const headers = await register(page);
  const before = (await (await page.request.get('/products?search=Đèn')).json())[0];
  await startCheckout(page, 'Đèn bàn Noma');
  await page.getByRole('radio', { name: 'Thất bại', exact: true }).check();
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Chưa hoàn tất thanh toán.');
  await expect(page.getByRole('dialog')).not.toContainText('Món đồ đã có chủ mới.');
  const orders = await (await page.request.get('/orders', { headers })).json();
  expect(orders[0].status).toBe('PAYMENT_FAILED');
  expect(orders[0].payment_status).toBe('FAILED');
  expect(orders[0].cart_cleanup_status).toBe('NOT_REQUIRED');
  expect((await (await page.request.get('/cart', { headers })).json()).items[0].quantity).toBe(1);
  expect((await (await page.request.get(`/products/${before.id}`)).json()).stock).toBe(
    before.stock,
  );
});
test('a lost checkout response retries the same operation without a second reservation', async ({
  page,
}) => {
  await page.goto('/');
  const headers = await register(page);
  await page.getByRole('button', { name: 'Thêm Balo vải Gọn vào giỏ', exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm' }).click();
  const keys = [];
  await page.route(
    '**/orders/checkout',
    async (route) => {
      keys.push(route.request().headers()['idempotency-key']);
      const result = await route.fetch();
      expect(result.status()).toBe(201);
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: '{"detail":"Service unavailable"}',
      });
    },
    { times: 1 },
  );
  await page.getByLabel('Họ tên người nhận', { exact: true }).fill('Nguyen Van A');
  await page.getByLabel('Số điện thoại', { exact: true }).fill(testPhone(page));
  await page.getByLabel('Địa chỉ nhận hàng', { exact: true }).fill('123 Nguyen Trai');
  await page.getByLabel('Tỉnh / Thành phố', { exact: true }).fill('Ho Chi Minh');
  await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  page.on('request', (request) => {
    if (request.url().endsWith('/orders/checkout')) keys.push(request.headers()['idempotency-key']);
  });
  await page.getByRole('button', { name: 'Thử xác nhận lại đơn', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Thanh toán thử nghiệm');
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
  const orders = await (await page.request.get('/orders', { headers })).json();
  expect(orders).toHaveLength(1);
  expect(orders[0].status).toBe('PENDING_PAYMENT');
  const result = await page.request.post(`/orders/${orders[0].id}/cancel`, { headers });
  expect((await result.json()).status).toBe('CANCELLED');
});
test('offline catalog is clearly marked and sample purchases are disabled', async ({ page }) => {
  await page.route('**/products?**', (route) =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: '{"detail":"Unavailable"}',
    }),
  );
  await page.goto('/');
  await expect(page.locator('.sample-note')).toContainText('bộ sưu tập mẫu');
  await expect(page.getByRole('button', { name: 'Thêm Cốc gốm Lặng vào giỏ' })).toBeDisabled();
  await page.getByRole('link', { name: 'Cốc gốm Lặng', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Chưa mở bán', exact: true })).toBeDisabled();
});

test('stock disappearing before checkout keeps the cart and creates no order', async ({ page }) => {
  await page.goto('/');
  const headers = await register(page);
  await page.getByRole('button', { name: 'Thêm Sổ tay Bản vào giỏ', exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  const admin = await page.request.post('/auth/login', {
    data: { email: 'admin@example.com', password: 'Integration-admin-password-123' },
  });
  const { access_token } = await admin.json();
  const product = (await (await page.request.get('/products?search=Sổ')).json())[0];
  const adminHeaders = { Authorization: `Bearer ${access_token}` };
  await page.request.patch(`/products/${product.id}/stock`, {
    headers: adminHeaders,
    data: { stock: 0, expected_stock_version: product.stock_version },
  });
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm' }).click();
  await page.getByLabel('Họ tên người nhận', { exact: true }).fill('Nguyen Van A');
  await page.getByLabel('Số điện thoại', { exact: true }).fill(testPhone(page));
  await page.getByLabel('Địa chỉ nhận hàng', { exact: true }).fill('123 Nguyen Trai');
  await page.getByLabel('Tỉnh / Thành phố', { exact: true }).fill('Ho Chi Minh');
  await expect(page.getByRole('dialog').getByRole('alert')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true })).toBeDisabled();
  expect(await (await page.request.get('/orders', { headers })).json()).toHaveLength(0);
  expect((await (await page.request.get('/cart', { headers })).json()).items).toHaveLength(1);
  await page.request.patch(`/products/${product.id}/stock`, {
    headers: adminHeaders,
    data: { stock: product.stock, expected_stock_version: product.stock_version + 1 },
  });
});

test('admin creates, edits, archives and reopens a product through the interface', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).first().click();
  const login = page.getByRole('dialog');
  await login.getByLabel('Email', { exact: true }).fill('admin@example.com');
  await login.getByLabel('Mật khẩu', { exact: true }).fill('Integration-admin-password-123');
  await login.getByRole('button', { name: 'Đăng nhập', exact: true }).last().click();
  await expect(login).not.toBeVisible();
  await page
    .locator('header')
    .getByRole('button', { name: 'Tài khoản của bạn', exact: true })
    .click();
  await page.getByRole('link', { name: 'Quản lý sản phẩm', exact: true }).click();
  await page.getByRole('button', { name: 'Thêm sản phẩm', exact: true }).click();
  const form = page.getByRole('dialog');
  await form.getByLabel('Tên sản phẩm', { exact: true }).fill('Chậu gốm kiểm thử');
  await form.getByLabel('Giá bán (đ)', { exact: true }).fill('125000');
  await form.getByLabel('Tồn kho', { exact: true }).fill('3');
  await form.getByLabel('Tải ảnh', { exact: false }).setInputFiles({
    name: 'test.png',
    mimeType: 'image/png',
    buffer: Buffer.from(
      'iVBORw0KGgoAAAANSUhEUgAAABQAAAAUCAIAAAAC64paAAAAK0lEQVR4nGNkaGAgGzCRr5VhVDOpgIlkHUhgVDOJgIlUDchgVDOJgKIAAwDFMgCoOrIAcgAAAABJRU5ErkJggg==',
      'base64',
    ),
  });
  await expect(form.getByLabel('Ảnh sản phẩm', { exact: true })).toHaveValue(
    /\/products\/media\/[a-f0-9]+\.webp/,
  );
  await form.getByRole('button', { name: 'Lưu sản phẩm', exact: true }).click();
  await expect(page.getByRole('row').filter({ hasText: 'Chậu gốm kiểm thử' })).toBeVisible();
  await page.getByRole('button', { name: 'Sửa Chậu gốm kiểm thử', exact: true }).click();
  await form.getByLabel('Tồn kho', { exact: true }).fill('0');
  await form.getByRole('button', { name: 'Lưu sản phẩm', exact: true }).click();
  await expect(
    page
      .getByRole('row')
      .filter({ hasText: 'Chậu gốm kiểm thử' })
      .getByRole('cell', { name: '0', exact: true }),
  ).toBeVisible();
  const product = (await (await page.request.get('/products?search=Chậu')).json())[0];
  expect(product.stock).toBe(0);
  expect(product.price).toBe('125000.00');
  expect((await page.request.get(product.image_url)).status()).toBe(200);
  await page.goto(`/san-pham/${product.id}`);
  await expect(page.getByRole('button', { name: 'Thêm vào giỏ', exact: true })).toBeDisabled();
  await page.goto('/quan-ly?tab=products');
  await page.getByRole('button', { name: 'Ngừng bán Chậu gốm kiểm thử', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Ngừng bán', exact: true }).click();
  await expect(page.getByRole('row').filter({ hasText: 'Chậu gốm kiểm thử' })).toContainText(
    'Ngừng bán',
  );
  expect((await (await page.request.get(`/products/${product.id}`)).json()).is_active).toBe(false);
  await page.goto('/quan-ly?tab=audit');
  await expect(page.getByRole('heading', { name: 'Nhật ký cửa hàng', exact: true })).toBeVisible();
  await expect(page.locator('.admin-table')).toContainText('Ngừng bán sản phẩm');
});

test('admin coupon, discounted payment, revenue periods and store review response', async ({
  page,
  browser,
}) => {
  const admin = await browser.newPage();
  try {
    const adminHeaders = await adminSession(admin, 'coupons');
    const code = 'WEB10-' + crypto.randomUUID().slice(0, 6).toUpperCase();
    const before = await (
      await admin.request.get('/orders/admin/revenue', { headers: adminHeaders })
    ).json();
    await admin.getByRole('button', { name: 'Tạo mã giảm giá', exact: true }).click();
    const editor = admin.getByRole('dialog');
    await editor.getByLabel('Mã giảm giá', { exact: true }).fill(code);
    await editor.getByLabel('Giá trị giảm (%)', { exact: true }).fill('10');
    await editor.getByLabel('Đơn tối thiểu (VND)', { exact: true }).fill('100000');
    await editor.getByLabel('Giảm tối đa (VND)', { exact: true }).fill('20000');
    await editor.getByLabel('Tổng lượt sử dụng', { exact: true }).fill('2');
    await editor.getByRole('button', { name: 'Lưu mã giảm giá', exact: true }).click();
    await expect(admin.getByRole('row').filter({ hasText: code })).toBeVisible();
    await page.goto('/');
    const customer = await register(page);
    await applyCode(page, code);
    await expect(page.locator('.coupon-applied')).toContainText(code);
    await expect(page.locator('.cart-payable strong')).toContainText('191.500');
    await page.getByLabel('Họ tên người nhận', { exact: true }).fill('Nguyen Van A');
    await page.getByLabel('Số điện thoại', { exact: true }).fill(testPhone(page));
    await page.getByLabel('Địa chỉ nhận hàng', { exact: true }).fill('123 Nguyen Trai');
    await page.getByLabel('Tỉnh / Thành phố', { exact: true }).fill('Ho Chi Minh');
    await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
    await expect(page.getByRole('dialog')).toContainText('Thanh toán thử nghiệm');
    await expect(page.getByRole('dialog')).toContainText('−18.500');
    let coupons = await (
      await admin.request.get('/orders/admin/coupons', { headers: adminHeaders })
    ).json();
    expect(coupons.items.find((item) => item.coupon_code === code).reserved_uses).toBe(1);
    await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
    await expect(page.getByRole('dialog')).toContainText('Món đồ đã có chủ mới.');
    const order = (await (await page.request.get('/orders', { headers: customer })).json())[0];
    expect(order.status).toBe('PAID');
    expect(order.payment_status).toBe('SUCCEEDED');
    expect(order.subtotal_amount).toBe('185000.00');
    expect(order.discount_amount).toBe('18500.00');
    expect(order.total_amount).toBe('191500.00');
    const transaction = await (
      await page.request.get('/payments/' + order.payment_id, { headers: customer })
    ).json();
    expect(transaction.amount).toBe('191500.00');
    await page.request.post('/orders/' + order.id + '/pay', {
      headers: customer,
      data: { outcome: 'success' },
    });
    await fulfillOrder(admin, adminHeaders, order.id);
    const after = await (
      await admin.request.get('/orders/admin/revenue', { headers: adminHeaders })
    ).json();
    expect(Number(after.summary.revenue_amount) - Number(before.summary.revenue_amount)).toBe(
      191500,
    );
    expect(after.summary.paid_orders - before.summary.paid_orders).toBe(1);
    coupons = await (
      await admin.request.get('/orders/admin/coupons', { headers: adminHeaders })
    ).json();
    const coupon = coupons.items.find((item) => item.coupon_code === code);
    expect(coupon.consumed_uses).toBe(1);
    expect(coupon.reserved_uses).toBe(0);
    await page.getByRole('link', { name: 'Xem đơn hàng', exact: true }).click();
    await page.getByRole('link', { name: 'Viết đánh giá', exact: true }).click();
    const comment = 'Gốm đẹp, cần đóng gói kỹ hơn. ' + code;
    await page.getByRole('button', { name: '3 sao', exact: true }).click();
    await page.getByLabel('Lời chia sẻ', { exact: false }).fill(comment);
    await page
      .locator('input[type=file][aria-label="Ảnh đánh giá"]')
      .setInputFiles('public/images/mug.jpg');
    await page.getByRole('button', { name: 'Gửi đánh giá', exact: true }).click();
    await expect(page.locator('.review-item').filter({ hasText: comment })).toBeVisible();
    await admin
      .getByRole('navigation', { name: 'Quản trị cửa hàng' })
      .getByRole('button', { name: 'Đánh giá', exact: true })
      .click();
    await admin.getByLabel('Lọc đánh giá theo sao').selectOption('3');
    const reviewCard = admin.locator('.admin-review-card').filter({ hasText: comment });
    await expect(reviewCard.locator('.review-author')).toHaveText('Khách của Mộc');
    await expect(reviewCard.locator('.photo-tile img')).toBeVisible();
    await reviewCard.getByRole('button', { name: 'Phản hồi khách' }).click();
    await admin
      .getByLabel('Nội dung phản hồi', { exact: true })
      .fill('Mộc cảm ơn và sẽ kiểm tra đóng gói.');
    await admin.getByRole('button', { name: 'Lưu phản hồi', exact: true }).click();
    await expect(reviewCard.locator('.shop-reply')).toContainText('kiểm tra đóng gói');
    await page.reload();
    const publicCard = page.locator('.review-item').filter({ hasText: comment });
    await expect(publicCard.locator('.shop-reply')).toContainText('kiểm tra đóng gói');
    const reviews = await (
      await page.request.get('/reviews?product_id=' + order.items[0].product_id)
    ).json();
    const review = reviews.find((item) => item.comment === comment);
    expect(review.rating).toBe(3);
    expect(review.verified_purchase).toBe(true);
    await admin
      .getByRole('navigation', { name: 'Quản trị cửa hàng' })
      .getByRole('button', { name: 'Tổng quan', exact: true })
      .click();
    for (const [period, label] of [
      ['day', 'Ngày'],
      ['week', 'Tuần'],
      ['month', 'Tháng'],
      ['year', 'Năm'],
    ]) {
      if (period !== 'day') {
        const responsePromise = admin.waitForResponse(
          (response) =>
            response.url().includes('/orders/admin/revenue?') &&
            response.url().includes('period=' + period),
        );
        await admin
          .getByRole('group', { name: 'Chu kỳ báo cáo' })
          .getByRole('button', { name: label, exact: true })
          .click();
        expect((await (await responsePromise).json()).period).toBe(period);
      }
      await expect(admin.locator('.metric-card').first().locator('strong')).not.toHaveText('—');
    }
    const downloadPromise = admin.waitForEvent('download');
    await admin.getByRole('button', { name: 'Xuất CSV', exact: true }).click();
    expect((await downloadPromise).suggestedFilename()).toMatch(/^doanh-thu-/);
    await admin.evaluate(() => document.fonts.ready);
    await admin.screenshot({ path: test.info().outputPath('admin-desktop.png'), fullPage: true });
    await admin.setViewportSize({ width: 390, height: 844 });
    await admin.screenshot({ path: test.info().outputPath('admin-mobile.png'), fullPage: true });
    await expect.poll(() => admin.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
    await page.getByRole('button', { name: 'Thêm vào giỏ', exact: true }).click();
    await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm', exact: true }).click();
    await page.getByLabel('Mã giảm giá', { exact: true }).fill(code);
    await page.getByRole('button', { name: 'Áp dụng', exact: true }).click();
    await expect(page.getByRole('alert')).toContainText('đủ lượt');
  } finally {
    await admin.close();
  }
});
test('failed discounted payment returns coupon capacity and is excluded from revenue', async ({
  page,
}) => {
  const login = await page.request.post('/auth/login', {
    data: { email: 'admin@example.com', password: 'Integration-admin-password-123' },
  });
  const adminHeaders = { Authorization: 'Bearer ' + (await login.json()).access_token };
  const code = 'FAIL-' + crypto.randomUUID().slice(0, 6).toUpperCase();
  const before = await (
    await page.request.get('/orders/admin/revenue', { headers: adminHeaders })
  ).json();
  const response = await page.request.post('/orders/admin/coupons', {
    headers: adminHeaders,
    data: {
      coupon_code: code,
      kind: 'FIXED',
      value: '10000',
      min_subtotal: '100000',
      usage_limit: 1,
      per_customer_limit: 1,
      starts_at: new Date(Date.now() - 86400000).toISOString(),
      ends_at: new Date(Date.now() + 86400000).toISOString(),
    },
  });
  expect(response.status()).toBe(201);
  await page.goto('/');
  const customer = await register(page);
  await applyCode(page, code);
  await expect(page.locator('.coupon-applied')).toContainText(code);
  await page.getByLabel('Họ tên người nhận', { exact: true }).fill('Nguyen Van A');
  await page.getByLabel('Số điện thoại', { exact: true }).fill(testPhone(page));
  await page.getByLabel('Địa chỉ nhận hàng', { exact: true }).fill('123 Nguyen Trai');
  await page.getByLabel('Tỉnh / Thành phố', { exact: true }).fill('Ho Chi Minh');
  await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
  await page.getByRole('radio', { name: 'Thất bại', exact: true }).check();
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Chưa hoàn tất thanh toán.');
  const report = await (
    await page.request.get('/orders/admin/revenue', { headers: adminHeaders })
  ).json();
  expect(report.summary.revenue_amount).toBe(before.summary.revenue_amount);
  const coupons = await (
    await page.request.get('/orders/admin/coupons', { headers: adminHeaders })
  ).json();
  const coupon = coupons.items.find((item) => item.coupon_code === code);
  expect(coupon.remaining_uses).toBe(1);
  expect(coupon.reserved_uses).toBe(0);
  expect(coupon.consumed_uses).toBe(0);
  const order = (await (await page.request.get('/orders', { headers: customer })).json())[0];
  expect(order.status).toBe('PAYMENT_FAILED');
  expect(order.total_amount).toBe('200000.00');
});
test('expired coupon shows its reason and creates no order', async ({ page }) => {
  const login = await page.request.post('/auth/login', {
    data: { email: 'admin@example.com', password: 'Integration-admin-password-123' },
  });
  const adminHeaders = { Authorization: 'Bearer ' + (await login.json()).access_token };
  const code = 'OLD-' + crypto.randomUUID().slice(0, 6).toUpperCase();
  expect(
    (
      await page.request.post('/orders/admin/coupons', {
        headers: adminHeaders,
        data: {
          coupon_code: code,
          kind: 'PERCENT',
          value: '10',
          starts_at: '2020-01-01T00:00:00Z',
          ends_at: '2020-02-01T00:00:00Z',
        },
      })
    ).status(),
  ).toBe(201);
  await page.goto('/');
  const customer = await register(page);
  await applyCode(page, code);
  await expect(page.getByRole('alert')).toContainText('hết hạn');
  await expect(page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true })).toBeDisabled();
  expect(await (await page.request.get('/orders', { headers: customer })).json()).toHaveLength(0);
});

test('email code recovery updates password and invalidates sessions across services', async ({
  page,
}) => {
  await page.goto('/');
  const headers = await register(page);
  const me = await (await page.request.get('/auth/me', { headers })).json();
  expect(me.is_email_verified).toBe(true);
  await page
    .locator('header')
    .getByRole('button', { name: 'Tài khoản của bạn', exact: true })
    .click();
  await page.getByRole('button', { name: 'Đăng xuất', exact: true }).click();
  await expect(
    page.locator('header').getByRole('button', { name: 'Đăng nhập', exact: true }),
  ).toBeVisible();
  const otherLogin = await page.request.post('/auth/login', {
    data: { email: me.email, password },
  });
  const oldHeaders = { Authorization: 'Bearer ' + (await otherLogin.json()).access_token };
  expect((await page.request.get('/cart', { headers: oldHeaders })).status()).toBe(200);
  await page.locator('header').getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Quên mật khẩu?', exact: true }).click();
  await dialog.getByLabel('Email', { exact: true }).fill(me.email);
  await dialog.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click();
  await expect(dialog.getByLabel('Mã xác nhận', { exact: true })).toBeVisible();
  await expect(dialog.getByLabel('Mật khẩu mới', { exact: true })).toHaveCount(0);
  await dialog.getByLabel('Mã xác nhận', { exact: true }).fill(mailCode(me.email));
  await dialog.getByRole('button', { name: 'Xác nhận mã', exact: true }).click();
  await expect(dialog.getByLabel('Mật khẩu mới', { exact: true })).toBeVisible();
  await dialog.getByLabel('Mật khẩu mới', { exact: true }).fill('Changed-browser-password-123');
  await dialog
    .getByLabel('Nhập lại mật khẩu mới', { exact: true })
    .fill('Changed-browser-password-123');
  await dialog.getByRole('button', { name: 'Lưu mật khẩu mới', exact: true }).click();
  await expect(dialog).toContainText('Đã đổi mật khẩu');
  expect((await page.request.get('/cart', { headers: oldHeaders })).status()).toBe(401);
  expect(
    (await page.request.post('/auth/login', { data: { email: me.email, password } })).status(),
  ).toBe(401);
  await dialog.getByLabel('Mật khẩu', { exact: true }).fill('Changed-browser-password-123');
  await dialog.getByRole('button', { name: 'Đăng nhập', exact: true }).last().click();
  await expect(dialog).not.toBeVisible();
});

test('admin fulfills a paid order sequentially and customer sees tracking', async ({
  page,
  browser,
}) => {
  await page.goto('/');
  const headers = await register(page);
  await startCheckout(page);
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Món đồ đã có chủ mới.');
  const order = (await (await page.request.get('/orders', { headers })).json())[0];
  const admin = await browser.newPage();
  try {
    const adminHeaders = await adminSession(admin, 'orders');
    await admin
      .getByLabel('Tìm đơn', { exact: true })
      .fill('#' + order.id.slice(0, 8).toUpperCase());
    await admin.getByRole('button', { name: 'Tìm', exact: true }).click();
    const row = admin.getByRole('row').filter({ hasText: order.id.slice(0, 8).toUpperCase() });
    await expect(row).toHaveCount(1);
    await admin.screenshot({ path: '../.tools/admin-orders-desktop.png', fullPage: true });
    await admin.setViewportSize({ width: 390, height: 844 });
    await expect.poll(() => admin.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
    await admin.screenshot({ path: '../.tools/admin-orders-mobile.png', fullPage: true });
    await admin.setViewportSize({ width: 1440, height: 1000 });
    await row.getByRole('button', { name: 'Chi tiết', exact: true }).click();
    const dialog = admin.getByRole('dialog');
    await dialog.getByRole('button', { name: 'Chuyển sang: Đang đóng gói', exact: true }).click();
    await dialog.getByLabel('Đơn vị vận chuyển', { exact: true }).fill('Giao hàng demo');
    await dialog.getByLabel('Mã vận đơn', { exact: true }).fill('BROWSER-TRACK');
    await dialog.getByRole('button', { name: 'Chuyển sang: Đang giao hàng', exact: true }).click();
    await expect(dialog).toContainText('BROWSER-TRACK');
    await dialog.getByRole('button', { name: 'Chuyển sang: Đã giao hàng', exact: true }).click();
    await expect(dialog.locator('.order-history')).toContainText('Đã giao hàng');
    const updated = (
      await (
        await admin.request.get('/orders/admin/list?search=' + order.id, { headers: adminHeaders })
      ).json()
    )[0];
    expect(updated.status).toBe('PAID');
    expect(updated.fulfillment_status).toBe('DELIVERED');
    await page.goto('/don-hang');
    await expect(page.locator('.order-card')).toContainText('BROWSER-TRACK');
    await expect(page.locator('.order-card')).toContainText('Đã giao hàng');
    await page.screenshot({ path: '../.tools/orders-desktop.png', fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
    await page.screenshot({ path: '../.tools/orders-mobile.png', fullPage: true });
  } finally {
    await admin.close();
  }
});

test('profile updates persist across reload and fill the next delivery address', async ({
  page,
}) => {
  await page.goto('/');
  const headers = await register(page);
  await page
    .locator('header')
    .getByRole('button', { name: 'Tài khoản của bạn', exact: true })
    .click();
  await page.getByRole('link', { name: 'Hồ sơ cá nhân', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Hồ sơ cá nhân', exact: true })).toBeVisible();
  await page.getByLabel('Họ và tên', { exact: true }).fill('Nguyễn An');
  await page.getByLabel('Số điện thoại', { exact: true }).fill('0912345678');
  await page.getByLabel('Ngày sinh', { exact: true }).fill('2000-01-02');
  await page.getByLabel('Địa chỉ nhận hàng', { exact: true }).fill('123 Nguyễn Trãi');
  await page.getByLabel('Tỉnh / Thành phố', { exact: true }).fill('Hồ Chí Minh');
  await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
  await expect(page.locator('.profile-form-footer').getByRole('status')).toContainText(
    'Đã lưu thông tin cá nhân',
  );
  await page.reload();
  await expect(page.getByLabel('Họ và tên', { exact: true })).toHaveValue('Nguyễn An');
  const me = await (await page.request.get('/auth/me', { headers })).json();
  expect(me.full_name).toBe('Nguyễn An');
  expect(me.address).toBe('123 Nguyễn Trãi');
  expect(me.date_of_birth).toBe('2000-01-02');
  await page.screenshot({ path: '../.tools/profile-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: '../.tools/profile-mobile.png', fullPage: true });
  await page.goto('/');
  await page.getByRole('button', { name: 'Thêm Cốc gốm Lặng vào giỏ', exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm', exact: true }).click();
  await expect(page.getByLabel('Họ tên người nhận', { exact: true })).toHaveValue('Nguyễn An');
  await expect(page.getByLabel('Địa chỉ nhận hàng', { exact: true })).toHaveValue(
    '123 Nguyễn Trãi',
  );
});

test('unknown email stays on forgot-password step without sending a code or opening password fields', async ({
  page,
}) => {
  await page.goto('/');
  await page.locator('header').getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Quên mật khẩu?', exact: true }).click();
  await dialog
    .getByLabel('Email', { exact: true })
    .fill('unknown-' + crypto.randomUUID() + '@example.com');
  await dialog.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click();
  await expect(dialog.getByRole('alert')).toContainText('chưa được đăng ký');
  await expect(dialog.getByLabel('Mã xác nhận', { exact: true })).toHaveCount(0);
  await expect(dialog.getByLabel('Mật khẩu mới', { exact: true })).toHaveCount(0);
  await expect(dialog.getByRole('button', { name: 'Gửi mã xác nhận', exact: true })).toBeVisible();
});

test('cart keeps later additions and payment retries do not subtract again', async ({ page }) => {
  await page.goto('/');
  const headers = await register(page);
  const before = (await (await page.request.get('/products?search=Cốc')).json())[0];
  await startCheckout(page);
  const order = (await (await page.request.get('/orders', { headers })).json())[0];
  expect((await (await page.request.get(`/products/${before.id}`)).json()).stock).toBe(
    before.stock - 1,
  );
  expect(
    (
      await page.request.put(`/cart/items/${before.id}`, { headers, data: { quantity: 3 } })
    ).status(),
  ).toBe(200);
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Món đồ đã có chủ mới.');
  await expect(page.locator('.bag-count')).toHaveText('2');
  const replay = await page.request.post(`/orders/${order.id}/pay`, {
    headers,
    data: { outcome: 'success' },
  });
  expect((await replay.json()).cart_cleanup_status).toBe('APPLIED');
  expect((await (await page.request.get('/cart', { headers })).json()).items[0].quantity).toBe(2);
  expect((await (await page.request.get(`/products/${before.id}`)).json()).stock).toBe(
    before.stock - 1,
  );
});

test('first phone saves without OTP; replacement uses email and cannot be deleted', async ({
  page,
}) => {
  await page.goto('/');
  const headers = await register(page);
  const me = await (await page.request.get('/auth/me', { headers })).json();
  await page.goto('/tai-khoan');
  const input = page.getByLabel('Số điện thoại', { exact: true });
  await input.fill(testPhone(page));
  await expect(page.getByRole('button', { name: 'Gửi mã qua email', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
  await expect(page.locator('.phone-saved')).toBeVisible();
  const old = (await (await page.request.get('/auth/me', { headers })).json()).phone;
  await input.fill('');
  await expect(page.getByRole('alert')).toContainText('Không thể xóa');
  await expect(page.getByRole('button', { name: 'Lưu thay đổi', exact: true })).toBeDisabled();
  const replacement = nextPhone('091');
  await input.fill(replacement);
  await page.getByRole('button', { name: 'Gửi mã qua email', exact: true }).click();
  await expect(page.getByLabel('Mã xác nhận từ email', { exact: true })).toBeVisible();
  await expect.poll(() => mailCode(me.email)).not.toBeNull();
  const actual = mailCode(me.email);
  await page
    .getByLabel('Mã xác nhận từ email', { exact: true })
    .fill(actual === '000000' ? '999999' : '000000');
  await page.getByRole('button', { name: 'Xác nhận đổi số', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('không hợp lệ');
  expect((await (await page.request.get('/auth/me', { headers })).json()).phone).toBe(old);
  await page.getByLabel('Mã xác nhận từ email', { exact: true }).fill(actual);
  await page.getByRole('button', { name: 'Xác nhận đổi số', exact: true }).click();
  await expect(page.locator('.phone-saved')).toBeVisible();
  expect((await (await page.request.get('/auth/me', { headers })).json()).phone).not.toBe(old);
  await page.reload();
  await expect(input).toHaveValue('+84' + replacement.slice(1));
});

test('phone remains unique across accounts without sending SMS', async ({ page, browser }) => {
  await page.goto('/');
  const ownerHeaders = await register(page);
  await page.goto('/tai-khoan');
  await page.getByLabel('Số điện thoại', { exact: true }).fill(testPhone(page));
  await page.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
  await expect(page.locator('.phone-saved')).toBeVisible();
  const owned = (await (await page.request.get('/auth/me', { headers: ownerHeaders })).json())
    .phone;
  const other = await browser.newPage();
  try {
    await other.goto('/');
    const otherHeaders = await register(other);
    await other.goto('/tai-khoan');
    await other.getByLabel('Số điện thoại', { exact: true }).fill(owned);
    await other.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
    await expect(other.getByRole('alert')).toContainText('tài khoản khác');
    expect(
      (await (await other.request.get('/auth/me', { headers: otherHeaders })).json()).phone,
    ).toBeNull();
    await other.getByLabel('Số điện thoại', { exact: true }).fill(testPhone(other));
    await other.getByRole('button', { name: 'Lưu thay đổi', exact: true }).click();
    await expect(other.locator('.phone-saved')).toBeVisible();
    const second = await (await other.request.get('/auth/me', { headers: otherHeaders })).json();
    expect(second.phone).not.toBe(owned);
    expect(
      (await (await page.request.get('/auth/me', { headers: ownerHeaders })).json()).phone,
    ).toBe(owned);
  } finally {
    await other.close();
  }
});

test('changing the saved shipping phone in cart requires email before checkout', async ({
  page,
}) => {
  await page.goto('/');
  const headers = await register(page);
  const initial = await page.request.patch('/auth/me', {
    headers,
    data: { phone: testPhone(page) },
  });
  expect(initial.status()).toBe(200);
  const owner = await initial.json();
  await page.reload();
  await page.getByRole('button', { name: 'Thêm Cốc gốm Lặng vào giỏ', exact: true }).click();
  await expect(page.locator('.bag-count')).toHaveText('1');
  await page.getByRole('button', { name: 'Giỏ hàng, 1 sản phẩm', exact: true }).click();
  await page.getByLabel('Họ tên người nhận', { exact: true }).fill('Test Customer');
  const replacement = nextPhone('092');
  await page.getByLabel('Số điện thoại', { exact: true }).fill(replacement);
  await page.getByLabel('Địa chỉ nhận hàng', { exact: true }).fill('123 Nguyen Trai');
  await page.getByLabel('Tỉnh / Thành phố', { exact: true }).fill('Ha Noi');
  await expect(page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Gửi mã qua email', exact: true }).click();
  await expect(page.getByLabel('Mã xác nhận từ email', { exact: true })).toBeVisible();
  expect((await (await page.request.get('/auth/me', { headers })).json()).phone).toBe(owner.phone);
  await page.screenshot({ path: '../.tools/phone-change-email-cart.png', fullPage: true });
  await page.getByLabel('Mã xác nhận từ email', { exact: true }).fill(mailCode(owner.email));
  await page.getByRole('button', { name: 'Xác nhận đổi số', exact: true }).click();
  await expect(page.locator('.phone-saved')).toBeVisible();
  await page.getByRole('button', { name: 'Tiếp tục đặt hàng', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Thanh toán thử nghiệm');
  const order = (await (await page.request.get('/orders', { headers })).json())[0];
  expect(order.status).toBe('PENDING_PAYMENT');
  expect(order.shipping.phone).toBe('+84' + replacement.slice(1));
  expect((await (await page.request.get('/auth/me', { headers })).json()).phone).toBe(
    order.shipping.phone,
  );
});
