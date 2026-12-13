import { test, expect } from '@playwright/test';
import { register, startCheckout, adminSession, fulfillOrder } from './helpers/shop';

async function checkoutPaid(page) {
  await startCheckout(page);
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Món đồ đã có chủ mới.');
}

test('shipping quote and failed purchase reorder preserve the original order', async ({ page }) => {
  await page.goto('/');
  const customer = await register(page);
  await startCheckout(page);
  await expect(page.getByRole('dialog')).toContainText('210.000');
  await page.getByRole('radio', { name: 'Thất bại', exact: true }).click();
  await page.getByRole('button', { name: 'Xác nhận thanh toán', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('Lần thanh toán thử này không thành công');
  await page.getByRole('dialog').getByRole('link', { name: 'Xem đơn hàng', exact: true }).click();
  await page.getByRole('button', { name: 'Đặt lại và thanh toán', exact: true }).click();
  await page
    .getByRole('dialog')
    .getByRole('button', { name: 'Tạo đơn và tiếp tục thanh toán', exact: true })
    .click();
  await expect(page.getByRole('dialog')).toContainText('Thanh toán thử nghiệm');
  const orders = await (await page.request.get('/orders', { headers: customer })).json();
  expect(orders).toHaveLength(2);
  const failed = orders.find((order) => order.status === 'PAYMENT_FAILED'),
    next = orders.find((order) => order.status === 'PENDING_PAYMENT');
  expect(next.replaces_order_id).toBe(failed.id);
  expect(next.shipping_fee).toBe('25000.00');
  expect(next.total_amount).toBe('210000.00');
});

test('customer cancellation and admin refund keep paid history and return stock once', async ({
  page,
  browser,
}) => {
  const admin = await browser.newPage();
  try {
    const adminHeaders = await adminSession(admin, 'returns');
    await page.goto('/');
    const customer = await register(page);
    const before = (await (await page.request.get('/products?search=Cốc')).json())[0];
    await checkoutPaid(page);
    await page.getByRole('dialog').getByRole('link', { name: 'Xem đơn hàng', exact: true }).click();
    await page.getByRole('button', { name: 'Yêu cầu hủy và hoàn tiền', exact: true }).click();
    const form = page.getByRole('dialog');
    await form
      .getByLabel('Lý do yêu cầu', { exact: true })
      .fill('Đã đặt nhầm sản phẩm, nhờ cửa hàng hủy giúp.');
    await form.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
    await expect(page.getByText('Chờ cửa hàng duyệt', { exact: true })).toBeVisible();
    await admin.reload();
    const orders = await (await page.request.get('/orders', { headers: customer })).json();
    const order = orders[0];
    const row = admin
      .getByRole('row')
      .filter({ hasText: '#' + order.id.slice(0, 8).toUpperCase() });
    await row.getByRole('button', { name: 'Xử lý', exact: true }).click();
    const dialog = admin.getByRole('dialog');
    await dialog
      .getByLabel('Ghi chú xử lý', { exact: true })
      .fill('Đơn chưa gửi, đồng ý hủy theo yêu cầu.');
    await dialog.getByRole('button', { name: 'Duyệt yêu cầu', exact: true }).click();
    await expect(dialog.getByText('Đã duyệt yêu cầu', { exact: true })).toBeVisible();
    await dialog
      .getByLabel('Ghi chú xử lý', { exact: true })
      .fill('Kiểm tra đủ số tiền, hoàn lại toàn bộ đơn thử.');
    await dialog.getByRole('checkbox').check();
    await dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }).click();
    await expect(dialog.getByText('Đã ghi nhận hoàn tiền', { exact: true })).toBeVisible();
    expect((await (await page.request.get('/products/' + before.id)).json()).stock).toBe(
      before.stock - 1,
    );
    await dialog
      .getByLabel('Ghi chú xử lý', { exact: true })
      .fill('Đã kiểm tra hàng còn bán được.');
    await dialog.getByRole('button', { name: 'Nhập lại hàng chưa gửi', exact: true }).click();
    await expect(dialog.getByText('Đã nhập lại kho', { exact: true })).toBeVisible();
    await admin.screenshot({ path: '../.tools/returns-desktop.png', fullPage: true });
    await admin.setViewportSize({ width: 390, height: 844 });
    await expect.poll(() => admin.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
    await admin.screenshot({ path: '../.tools/returns-mobile.png', fullPage: true });
    const after = await (
      await page.request.get('/orders/' + order.id, { headers: customer })
    ).json();
    expect(after.status).toBe('PAID');
    expect(after.payment_status).toBe('SUCCEEDED');
    expect((await (await page.request.get('/products/' + before.id)).json()).stock).toBe(
      before.stock,
    );
    const original = await (
      await page.request.get('/payments/' + order.payment_id, { headers: customer })
    ).json();
    expect(original.status).toBe('SUCCEEDED');
    const cases = await (await page.request.get('/orders/returns', { headers: customer })).json();
    expect(cases[0].refund_method).toBe('MANUAL');
    expect(cases[0].refund_id).toBeNull();
    const reports = await (
      await admin.request.get('/orders/admin/revenue?source=mock', { headers: adminHeaders })
    ).json();
    expect(Number(reports.summary.refund_amount)).toBeGreaterThanOrEqual(210000);
  } finally {
    await admin.close();
  }
});

test('reviews wait for delivery and returns wait for physical receipt of goods', async ({
  page,
  browser,
}) => {
  const admin = await browser.newPage();
  try {
    const adminHeaders = await adminSession(admin, 'orders');
    await page.goto('/');
    const customer = await register(page);
    await checkoutPaid(page);
    const order = (await (await page.request.get('/orders', { headers: customer })).json())[0];
    const body = {
      product_id: order.items[0].product_id,
      rating: 5,
      comment: 'Đã nhận được hàng, sản phẩm đúng mô tả.',
    };
    expect((await page.request.post('/reviews', { headers: customer, data: body })).status()).toBe(
      403,
    );
    await fulfillOrder(admin, adminHeaders, order.id);
    expect((await page.request.post('/reviews', { headers: customer, data: body })).status()).toBe(
      201,
    );
    await page.getByRole('dialog').getByRole('link', { name: 'Xem đơn hàng', exact: true }).click();
    await page.getByRole('button', { name: 'Yêu cầu trả hàng', exact: true }).click();
    await page
      .getByRole('dialog')
      .getByLabel('Lý do yêu cầu', { exact: true })
      .fill('Cần đổi lại sản phẩm, nhờ cửa hàng kiểm tra.');
    const evidence = page.locator('input[type=file][aria-label="Ảnh minh chứng"]');
    await evidence.setInputFiles('public/images/mug.jpg');
    await expect(page.getByRole('button', { name: 'Gỡ ảnh 1' })).toBeVisible();
    await page
      .getByRole('dialog')
      .getByRole('button', { name: 'Gửi yêu cầu', exact: true })
      .click();
    await expect(page.locator('.return-photos img')).toHaveJSProperty('complete', true);
    await expect(page.locator('.return-photos img')).toHaveAttribute('src', /^blob:/);
    await admin.goto('/quan-ly?tab=returns');
    const row = admin
      .getByRole('row')
      .filter({ hasText: '#' + order.id.slice(0, 8).toUpperCase() });
    await row.getByRole('button', { name: 'Xử lý', exact: true }).click();
    const dialog = admin.getByRole('dialog');
    await dialog.getByLabel('Ghi chú xử lý', { exact: true }).fill('Đang xem ảnh');
    await dialog.getByRole('button', { name: 'Xem ảnh minh chứng 1' }).click();
    await expect
      .poll(() => admin.locator('.photo-viewer img').evaluate((img) => img.naturalWidth))
      .toBeGreaterThan(0);
    await admin.keyboard.press('Escape');
    await expect(admin.locator('.photo-viewer')).toHaveCount(0);
    await expect(dialog.getByLabel('Ghi chú xử lý', { exact: true })).toHaveValue('Đang xem ảnh');
    await dialog
      .getByLabel('Ghi chú xử lý', { exact: true })
      .fill('Đồng ý nhận lại hàng để kiểm tra.');
    await dialog.getByRole('button', { name: 'Duyệt yêu cầu', exact: true }).click();
    await expect(
      dialog.getByRole('button', { name: 'Đã nhận lại hàng', exact: true }),
    ).toBeVisible();
    await expect(
      dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }),
    ).toHaveCount(0);
    const claims = await (
      await admin.request.get('/orders/admin/returns', { headers: adminHeaders })
    ).json();
    expect(claims.find((claim) => claim.order_id === order.id).status).toBe('APPROVED');
    const productUrl = '/products/' + order.items[0].product_id;
    const heldStock = (await (await page.request.get(productUrl)).json()).stock;
    await dialog.getByLabel('Ghi chú xử lý').fill('Cửa hàng đã nhận lại kiện hàng.');
    await dialog.getByRole('button', { name: 'Đã nhận lại hàng', exact: true }).click();
    await dialog.getByRole('spinbutton').fill('0');
    await dialog.getByLabel('Ghi chú xử lý').fill('Hàng bị hỏng, không thể bán lại.');
    await dialog.getByRole('button', { name: 'Lưu xử lý kho', exact: true }).click();
    await expect(dialog.getByText('Không nhập lại kho bán', { exact: true })).toBeVisible();
    await dialog.getByLabel('Ghi chú xử lý').fill('Đã hoàn khoản thanh toán thử.');
    await dialog.getByLabel('Mã tham chiếu hoàn tiền (nếu có)').fill('DEMO-RETURN');
    await dialog.getByRole('checkbox').check();
    await dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }).click();
    await expect(dialog.getByText('Đã ghi nhận hoàn tiền', { exact: true })).toBeVisible();
    await expect(dialog.getByText('DEMO-RETURN', { exact: true })).toBeVisible();
    expect((await (await page.request.get(productUrl)).json()).stock).toBe(heldStock);
  } finally {
    await admin.close();
  }
});
