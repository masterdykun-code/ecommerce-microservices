import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, errorText } from '../src/lib/api.js';

test('gateway errors tolerate missing details and retain order recovery references', () => {
  assert.equal(new ApiError(503, { detail: null }).orderId, null);
  const error = new ApiError(503, { detail: { message: 'Pending', order_id: 'existing', order_status: 'CHECKOUT_PENDING' } });
  assert.equal(error.orderId, 'existing');
  assert.equal(error.orderStatus, 'CHECKOUT_PENDING');
});
test('incorrect credentials are explained separately from an expired session', () => {
  assert.equal(errorText(new ApiError(401, { detail: 'Invalid email or password' })), 'Email hoặc mật khẩu chưa đúng.');
  assert.match(errorText(new ApiError(401, { detail: 'Invalid token' })), /Phiên đăng nhập/);
});
