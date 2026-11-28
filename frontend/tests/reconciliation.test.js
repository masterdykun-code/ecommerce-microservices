import test from 'node:test';
import assert from 'node:assert/strict';
import {
  comparePayment,
  paymentDateRange,
  sameAmount,
  reconciliationTime,
} from '../src/lib/reconciliation.js';

test('payment comparisons preserve precision for the full supported monetary range', () => {
  assert.equal(sameAmount('999999999999999999999999.99', '999999999999999999999999.98'), false);
  assert.equal(sameAmount('185000.0', '185000.00'), true);
  assert.equal(sameAmount('NaN', 'NaN'), false);
});

test('a pending order and successful payment remain waiting until order settlement', () => {
  const payment = {
    id: 'p',
    order_id: 'o',
    customer_id: 'c',
    currency: 'VND',
    amount: '185000',
    status: 'SUCCEEDED',
  };
  const order = {
    id: 'o',
    customer_id: 'c',
    currency: 'VND',
    total_amount: '185000.00',
    payment_id: 'p',
    status: 'PAYMENT_CONFIRMING',
  };
  assert.equal(comparePayment(order, payment).kind, 'waiting');
  assert.equal(
    comparePayment({ ...order, status: 'PAID', payment_status: 'SUCCEEDED' }, payment).kind,
    'matched',
  );
  assert.equal(comparePayment({ ...order, total_amount: '185001' }, payment).kind, 'mismatch');
  assert.equal(comparePayment({ ...order, status: 'PAYMENT_FAILED' }, payment).kind, 'mismatch');
});

test('payment filters use inclusive Vietnam dates independently of the computer timezone', () => {
  assert.deepEqual(paymentDateRange('2026-11-28', '2026-11-28'), {
    since: '2026-11-27T17:00:00.000Z',
    until: '2026-11-28T17:00:00.000Z',
  });
  assert.deepEqual(paymentDateRange('', ''), {});
  assert.throws(() => paymentDateRange('2026-02-31', '2026-03-01'));
  assert.throws(() => paymentDateRange('2026-12-01', '2026-11-28'));
});

test('a failed provider query remains a diagnostic alongside a confirmed payment', () => {
  const payment = {
    id: 'p',
    order_id: 'o',
    customer_id: 'c',
    currency: 'VND',
    amount: '690000',
    status: 'SUCCEEDED',
    last_error: 'QUERY_PROVIDER_99',
  };
  const order = {
    id: 'o',
    customer_id: 'c',
    currency: 'VND',
    total_amount: '690000.00',
    payment_id: 'p',
    status: 'PAID',
    payment_status: 'SUCCEEDED',
  };
  assert.equal(comparePayment(order, payment).kind, 'matched');
  assert.match(reconciliationTime('2026-11-28T14:12:40Z'), /21:12:40/);
});
