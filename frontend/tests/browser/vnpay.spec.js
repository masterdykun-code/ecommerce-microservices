import { test, expect } from '@playwright/test';

const ref = '1234567890abcdef1234567890abcdef';
const user = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'browser@example.com',
  role: 'customer',
  is_email_verified: true,
  full_name: 'Nguyen Van A',
  phone: '+84901234567',
};
const order = {
  id: '22222222-2222-4222-8222-222222222222',
  customer_id: user.id,
  status: 'PAYMENT_PENDING',
  payment_status: null,
  payment_id: '12345678-90ab-cdef-1234-567890abcdef',
  total_amount: '185000.00',
  subtotal_amount: '185000.00',
  discount_amount: '0',
  currency: 'VND',
  fulfillment_status: 'UNFULFILLED',
  cart_cleanup_status: 'PENDING',
  created_at: '2026-11-28T03:00:00Z',
  checkout_expires_at: '2026-11-28T03:30:00Z',
  items: [{ product_id: 1, product_name: 'Cốc gốm Lặng', quantity: 1, unit_price: '185000.00' }],
  shipping: null,
};

async function login(page) {
  await page.addInitScript(() =>
    sessionStorage.setItem('moc:session', JSON.stringify({ token: 'browser-payment-test-only' })),
  );
  await page.route('**/auth/me', (route) => route.fulfill({ json: user }));
  await page.route('**/orders/returns', (route) => route.fulfill({ json: [] }));
  await page.route('**/cart', (route) =>
    route.fulfill({ json: { customer_id: user.id, items: [] } }),
  );
}

test('VNPAY return ignores browser success flags and waits for the saved backend result', async ({
  page,
}) => {
  await login(page);
  await page.clock.install();
  let confirmed = false,
    syncs = 0;
  await page.route('**/payments/vnpay/sessions/' + ref, (route) =>
    route.fulfill({ json: { id: order.payment_id, order_id: order.id, status: 'PENDING' } }),
  );
  await page.route('**/orders/' + order.id + '/payment-sync', (route) => {
    syncs++;
    return route.fulfill({
      json: confirmed
        ? { ...order, status: 'PAID', payment_status: 'SUCCEEDED', cart_cleanup_status: 'APPLIED' }
        : order,
    });
  });
  await page.goto(
    '/thanh-toan/ket-qua?vnp_TxnRef=' + ref + '&vnp_ResponseCode=00&vnp_SecureHash=untrusted',
  );
  await expect(page.getByText(/Đang chờ xác nhận từ cổng thanh toán/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Thanh toán đã được xác nhận.' })).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp('ref=' + ref + '$'));
  confirmed = true;
  await page.clock.fastForward(3200);
  await expect(page.getByRole('heading', { name: 'Thanh toán đã được xác nhận.' })).toBeVisible();
  expect(syncs).toBeGreaterThanOrEqual(2);
});

test('unconfigured VNPAY checkout cannot fall back to a manual success choice', async ({
  page,
}) => {
  await login(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route(/\/orders(?:\?.*)?$/, (route) =>
    route.fulfill({ json: [{ ...order, status: 'PENDING_PAYMENT' }] }),
  );
  await page.route('**/payments/config', (route) =>
    route.fulfill({ json: { provider: 'vnpay_sandbox', configured: false, test_mode: true } }),
  );
  await page.goto('/don-hang');
  await page.getByRole('button', { name: 'Thanh toán', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText(/VNPAY Sandbox chưa được cấu hình/)).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Thanh toán qua VNPAY' })).toBeDisabled();
  await expect(dialog.getByRole('radio')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
