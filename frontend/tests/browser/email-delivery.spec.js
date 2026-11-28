import { test, expect } from '@playwright/test';

async function unverifiedLogin(page) {
  await page.locator('header').getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Email', { exact: true }).fill('cooldown@example.com');
  await dialog.getByLabel('Mật khẩu', { exact: true }).fill('Password-test-only-123');
  await dialog.getByRole('button', { name: 'Đăng nhập', exact: true }).last().click();
  await expect(dialog.getByLabel('Mã xác nhận', { exact: true })).toBeVisible();
  return dialog;
}

async function mockLogin(page) {
  await page.route('**/auth/login', (route) =>
    route.fulfill({ status: 403, json: { detail: 'EMAIL_NOT_VERIFIED' } }),
  );
}

test('email verification identifies the local mailbox and keeps cooldown when the dialog is reopened', async ({
  page,
}) => {
  await page.clock.install();
  await mockLogin(page);
  let sends = 0;
  await page.route('**/auth/email/request-code', (route) => {
    sends++;
    return route.fulfill({
      status: 202,
      json: {
        message: 'Yêu cầu gửi mã đã được tiếp nhận.',
        retry_after: 60,
        expires_in: 600,
        delivery_mode: 'local',
      },
    });
  });
  await page.goto('/');
  let dialog = await unverifiedLogin(page);
  const inbox = dialog.getByRole('link', { name: /Mở hộp thư nhận mã/ });
  await expect(inbox).toHaveAttribute('href', 'http://127.0.0.1:8025');
  await expect(dialog.getByRole('button', { name: /Gửi lại sau/ })).toBeDisabled();
  expect(sends).toBe(1);
  await dialog.getByRole('button', { name: 'Đóng', exact: true }).click();
  dialog = await unverifiedLogin(page);
  await expect(dialog.getByRole('button', { name: /Gửi lại sau/ })).toBeDisabled();
  await expect(dialog.getByRole('link', { name: /Mở hộp thư nhận mã/ })).toBeVisible();
  expect(sends).toBe(1);
  await page.clock.fastForward(61000);
  await dialog.getByRole('button', { name: 'Gửi lại mã xác nhận', exact: true }).click();
  await expect.poll(() => sends).toBe(2);
  await expect(dialog.getByRole('button', { name: /Gửi lại sau/ })).toBeDisabled();
});

test('server Retry-After controls resend and SMTP failure stays visible instead of reporting success', async ({
  page,
}) => {
  await page.clock.install();
  await mockLogin(page);
  let sends = 0;
  await page.route('**/auth/email/request-code', (route) => {
    sends++;
    return route.fulfill({
      status: sends === 1 ? 429 : 503,
      headers: { 'Retry-After': sends === 1 ? '120' : '60', 'X-Email-Delivery': 'email' },
      json: {
        detail:
          sends === 1
            ? 'Vui lòng chờ trước khi gửi lại mã.'
            : 'Chưa gửi được mã xác nhận. Vui lòng thử lại sau.',
      },
    });
  });
  await page.goto('/');
  const dialog = await unverifiedLogin(page);
  await expect(dialog.getByRole('button', { name: /Gửi lại sau/ })).toContainText('2 phút');
  await expect(dialog.getByRole('button', { name: /Gửi lại sau/ })).toBeDisabled();
  await expect(dialog.locator('.auth-local-mail')).toHaveCount(0);
  await page.clock.fastForward(61000);
  await expect(dialog.getByRole('button', { name: /Gửi lại sau/ })).toBeDisabled();
  expect(sends).toBe(1);
  await page.clock.fastForward(61000);
  await dialog.getByRole('button', { name: 'Gửi lại mã xác nhận', exact: true }).click();
  await expect(dialog.getByRole('alert')).toContainText('Chưa gửi được mã xác nhận');
  await expect(dialog.locator('.auth-message')).toHaveCount(0);
  await expect(dialog.getByRole('button', { name: /Gửi lại sau/ })).toBeDisabled();
  expect(sends).toBe(2);
});
