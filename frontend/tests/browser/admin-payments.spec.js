import { test, expect } from '@playwright/test';
import { resolve } from 'node:path';
const oid = '22222222-2222-4222-8222-222222222222',
  pid = '33333333-3333-4333-8333-333333333333',
  uid = '11111111-1111-4111-8111-111111111111';
const admin = { id: uid, email: 'admin@example.test', role: 'admin', is_email_verified: true };
const order = {
  id: oid,
  customer_id: uid,
  status: 'PAYMENT_PENDING',
  payment_id: pid,
  payment_status: null,
  total_amount: '185000.00',
  currency: 'VND',
  cart_cleanup_status: 'PENDING',
};
const payment = {
  id: pid,
  order_id: oid,
  customer_id: uid,
  status: 'PENDING',
  amount: '185000',
  currency: 'VND',
  created_at: '2026-11-28T03:00:00Z',
  expires_at: '2026-11-28T03:15:00Z',
  confirmed_at: null,
  provider_transaction_id: null,
  response_code: null,
  last_error: null,
  needs_attention: true,
};
async function setup(page, { role = 'admin', notifications = [] } = {}) {
  const state = {
    order: { ...order },
    payment: { ...payment },
    notifications,
    reconciles: [],
    retries: [],
    reads: [],
  };
  await page.addInitScript(() =>
    sessionStorage.setItem('moc:session', JSON.stringify({ token: 'browser-admin-test-only' })),
  );
  await page.route('**/auth/me', (route) => route.fulfill({ json: { ...admin, role } }));
  await page.route('**/cart', (route) => route.fulfill({ json: { customer_id: uid, items: [] } }));
  await page.route(/\/payments\/admin\/sessions(?:\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        items: [state.payment],
        total: 1,
        offset: 0,
        limit: 20,
        summary: {
          PENDING: Number(state.payment.status === 'PENDING'),
          SUCCEEDED: Number(state.payment.status === 'SUCCEEDED'),
          FAILED: 0,
          attention: 1,
        },
      },
    }),
  );
  await page.route('**/payments/admin/sessions/' + pid, (route) => {
    state.reads.push(route.request().method());
    return route.fulfill({ json: state.payment });
  });
  await page.route('**/orders/admin/' + oid + '/reconciliation', (route) => {
    state.reads.push(route.request().method());
    return route.fulfill({
      json: { order: state.order, history: [], notifications: state.notifications },
    });
  });
  await page.route('**/orders/admin/' + oid + '/reconcile-payment', (route) => {
    state.reconciles.push(route.request().method());
    return route.fulfill({
      status: 503,
      json: { detail: 'Manual reconciliation must not be requested by this screen.' },
    });
  });
  await page.goto('/quan-ly?tab=payments');
  return state;
}
async function inspect(page) {
  await page.getByRole('button', { name: 'Chi tiết giao dịch 22222222' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByText('Cổng thanh toán', { exact: true })).toBeVisible();
  return dialog;
}

test('admin payment details keep pending HTTP 200 data pending and never request manual reconciliation', async ({
  page,
}) => {
  const state = await setup(page);
  const dialog = await inspect(page);
  await expect(dialog.getByText('Đang xác nhận thanh toán', { exact: true })).toBeVisible();
  await expect(dialog.getByText('Đã thanh toán', { exact: true })).toHaveCount(0);
  await expect(dialog.getByLabel('Lý do đối soát', { exact: true })).toHaveCount(0);
  await expect(dialog.getByRole('button', { name: /Đối soát|Đối chiếu/ })).toHaveCount(0);
  Object.assign(state.payment, {
    status: 'SUCCEEDED',
    provider_transaction_id: '15752425',
    response_code: '00',
    confirmed_at: '2026-11-28T14:12:40Z',
  });
  Object.assign(state.order, {
    status: 'PAID',
    payment_status: 'SUCCEEDED',
    cart_cleanup_status: 'APPLIED',
  });
  await dialog.getByRole('button', { name: 'Tải trạng thái', exact: true }).click();
  await expect(dialog.getByText('Đã thanh toán', { exact: true })).toBeVisible();
  await expect(dialog.getByText('Đã cập nhật', { exact: true })).toBeVisible();
  expect(state.reads.length).toBeGreaterThanOrEqual(4);
  expect(state.reads.every((method) => method === 'GET')).toBe(true);
  expect(state.reconciles).toHaveLength(0);
  await page.screenshot({
    path: resolve('../.tools/admin-payments-readonly-desktop.png'),
    fullPage: true,
  });
});

test('admin confirmed payment details omit the removed query error action and countdown', async ({
  page,
}) => {
  const state = await setup(page);
  Object.assign(state.payment, {
    status: 'SUCCEEDED',
    provider_transaction_id: '15752425',
    response_code: '00',
    last_error: 'QUERY_PROVIDER_99',
    last_queried_at: '2026-11-28T14:12:40Z',
    retry_after: 299,
    confirmed_at: '2026-11-28T14:10:00Z',
  });
  Object.assign(state.order, {
    status: 'PAID',
    payment_status: 'SUCCEEDED',
    cart_cleanup_status: 'APPLIED',
  });
  const dialog = await inspect(page);
  await expect(dialog.getByText('Đã thanh toán', { exact: true })).toBeVisible();
  await expect(dialog.getByText(/QUERY_PROVIDER_99|Unexpected error|Đối soát lại sau/)).toHaveCount(
    0,
  );
  await expect(dialog.getByRole('textbox')).toHaveCount(0);
  await expect(dialog.getByText('Lịch sử đối soát', { exact: true })).toHaveCount(0);
  expect(state.reconciles).toHaveLength(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(dialog.getByText('Đã thanh toán', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({
    path: resolve('../.tools/admin-payments-readonly-mobile.png'),
    fullPage: true,
  });
});

test('admin payment details retain a warning when saved order and payment amounts disagree', async ({
  page,
}) => {
  const state = await setup(page);
  state.payment.amount = '1.00';
  const dialog = await inspect(page);
  await expect(dialog.getByRole('alert')).toContainText('Thông tin giao dịch và đơn không khớp');
  expect(state.reconciles).toHaveLength(0);
});

test('admin email retry requeues a dead email without changing payment or order status', async ({
  page,
}) => {
  const event = {
    id: '44444444-4444-4444-8444-444444444444',
    kind: 'ORDER_PLACED',
    status: 'DEAD',
    attempts: 6,
    last_error: 'SMTP_DELIVERY_FAILED',
    created_at: '2026-11-28T03:00:00Z',
  };
  const state = await setup(page, { notifications: [event] });
  await page.route('**/orders/admin/notifications/' + event.id + '/retry', (route) => {
    state.retries.push(route.request().postDataJSON());
    return route.fulfill({ json: { ...event, status: 'PENDING', attempts: 0, last_error: null } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  const dialog = await inspect(page);
  await dialog.getByRole('button', { name: 'Thử gửi lại', exact: true }).click();
  expect(state.retries).toHaveLength(0);
  await dialog
    .getByLabel('Lý do gửi lại email', { exact: true })
    .fill('Đã sửa cấu hình SMTP, gửi lại xác nhận.');
  await dialog.getByRole('button', { name: 'Thử gửi lại', exact: true }).click();
  await expect(dialog.getByText(/Đã đưa email vào hàng đợi/)).toBeVisible();
  await expect(dialog.getByText(/Chờ gửi · 0 lượt/)).toBeVisible();
  expect(state.retries).toHaveLength(1);
  expect(state.reconciles).toHaveLength(0);
  expect(state.order.status).toBe('PAYMENT_PENDING');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test('customer cannot open the admin payment screen', async ({ page }) => {
  await setup(page, { role: 'customer' });
  await expect(page.getByRole('heading', { name: 'Khu quản trị cửa hàng' })).toBeVisible();
  await expect(page.locator('.reconciliation-table')).toHaveCount(0);
});
