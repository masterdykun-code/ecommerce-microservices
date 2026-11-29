import { test, expect } from '@playwright/test';

const id = '44444444-4444-4444-8444-444444444444';
const oid = '22222222-2222-4222-8222-222222222222';
const uid = '11111111-1111-4111-8111-111111111111';

test('manual completion replaces a pending VNPAY query and requires confirmation', async ({
  page,
}) => {
  let row = {
    id,
    order_id: oid,
    customer_id: uid,
    kind: 'RETURN',
    reason: 'Returned goods received by the store',
    status: 'REFUND_PENDING',
    amount: '690000.00',
    stock_returned: true,
    refund_id: id,
    refund_method: null,
    refunded_at: null,
    last_error: 'REFUND_SERVICE_UNAVAILABLE',
    created_at: '2026-11-28T16:38:41Z',
    order: {
      id: oid,
      customer_id: uid,
      status: 'PAID',
      payment_status: 'SUCCEEDED',
      payment_provider: 'vnpay_sandbox',
      fulfillment_status: 'DELIVERED',
      total_amount: '690000.00',
      currency: 'VND',
      items: [],
    },
  };
  const actions = [],
    providerRequests = [];
  await page.addInitScript(() =>
    sessionStorage.setItem('moc:session', JSON.stringify({ token: 'browser-manual-refund-test' })),
  );
  await page.route('**/auth/me', (route) =>
    route.fulfill({
      json: { id: uid, email: 'admin@example.test', role: 'admin', is_email_verified: true },
    }),
  );
  await page.route('**/cart', (route) => route.fulfill({ json: { customer_id: uid, items: [] } }));
  await page.route(/\/orders\/admin\/returns\?.*$/, (route) => route.fulfill({ json: [row] }));
  await page.route('**/orders/admin/returns/' + id + '/action', (route) => {
    const body = route.request().postDataJSON();
    actions.push(body);
    expect(body.action).toBe('refund');
    expect(body.confirmed).toBe(true);
    row = {
      ...row,
      status: 'REFUNDED',
      refund_method: 'MANUAL',
      refund_confirmed_by: uid,
      refunded_at: '2026-11-29T03:00:00Z',
      admin_note: body.note,
      last_error: null,
    };
    return route.fulfill({ json: row });
  });
  page.on('request', (request) => {
    if (request.url().includes('/payments/')) providerRequests.push(request.url());
  });
  await page.goto('/quan-ly?tab=returns');
  await page.getByRole('button', { name: 'Xử lý', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(
    dialog.getByRole('button', { name: 'Kiểm tra kết quả hoàn tiền', exact: true }),
  ).toHaveCount(0);
  await expect(dialog).toContainText('hệ thống không tự chuyển tiền');
  await dialog
    .getByLabel('Ghi chú xử lý', { exact: true })
    .fill('Đã hoàn theo thỏa thuận với khách, tham chiếu MANUAL-01.');
  await dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }).click();
  await expect(dialog.getByRole('alert')).toContainText('Cần xác nhận');
  expect(actions).toHaveLength(0);
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }).click();
  await expect(dialog.getByText('Đã ghi nhận hoàn tiền', { exact: true })).toBeVisible();
  await expect(dialog).toContainText('Quản trị xác nhận');
  expect(actions).toHaveLength(1);
  expect(providerRequests).toHaveLength(0);
  await expect(
    dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }),
  ).toHaveCount(0);
});

test('stale admin return refreshes the open dialog after another admin completes it', async ({
  page,
}) => {
  let row = {
    id,
    order_id: oid,
    customer_id: uid,
    kind: 'CANCEL',
    reason: 'Customer cancellation request',
    status: 'REFUND_PENDING',
    amount: '690000.00',
    stock_returned: true,
    refund_method: null,
    created_at: '2026-11-29T00:00:00Z',
    order: { id: oid, payment_provider: 'vnpay_sandbox', fulfillment_status: 'UNFULFILLED' },
  };
  let posts = 0;
  await page.addInitScript(() =>
    sessionStorage.setItem('moc:session', JSON.stringify({ token: 'browser-test-only' })),
  );
  await page.route('**/auth/me', (route) =>
    route.fulfill({
      json: { id: uid, email: 'admin@example.test', role: 'admin', is_email_verified: true },
    }),
  );
  await page.route('**/cart', (route) => route.fulfill({ json: { customer_id: uid, items: [] } }));
  await page.route(/\/orders\/admin\/returns\?.*$/, (route) => route.fulfill({ json: [row] }));
  await page.route('**/orders/admin/returns/' + id + '/action', (route) => {
    posts++;
    row = {
      ...row,
      status: 'REFUNDED',
      refund_method: 'MANUAL',
      refunded_at: '2026-11-29T03:00:00Z',
      admin_note: 'Handled by another administrator.',
    };
    return route.fulfill({ status: 409, json: { detail: 'Yêu cầu đã thay đổi. Hãy tải lại.' } });
  });
  await page.goto('/quan-ly?tab=returns');
  await page.getByRole('button', { name: 'Xử lý', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog
    .getByLabel('Ghi chú xử lý', { exact: true })
    .fill('Manually processed outside application.');
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }).click();
  await expect(dialog.getByText('Đã ghi nhận hoàn tiền', { exact: true })).toBeVisible();
  await expect(dialog).toContainText('Handled by another administrator.');
  await expect(
    dialog.getByRole('button', { name: 'Ghi nhận đã hoàn tiền', exact: true }),
  ).toHaveCount(0);
  expect(posts).toBe(1);
});
