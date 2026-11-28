import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  cents,
  confirmedPaid,
  formatCents,
  lineMoney,
  money,
  recoveryOutcome,
} from '../src/lib/format.js';

test('monetary display preserves decimal amounts and large totals', () => {
  assert.equal(cents('19.95') * 2n + cents('10.10'), 5000n);
  assert.equal(lineMoney('12.25', 2), '24,50\u00a0₫');
  assert.equal(formatCents(999999999999999999n), '9.999.999.999.999.999,99\u00a0₫');
  assert.equal(money('invalid'), '—');
});
test('only a confirmed order and payment combination means paid', () => {
  assert.equal(confirmedPaid({ status: 'PAID', payment_status: 'SUCCEEDED' }), true);
  for (const order of [
    { status: 'PAYMENT_CONFIRMING', payment_status: 'SUCCEEDED' },
    { status: 'PAID', payment_status: 'FAILED' },
    { status: 'PAYMENT_FAILED', payment_status: 'FAILED' },
    { status: 'PAID', payment_status: null },
  ])
    assert.equal(confirmedPaid(order), false);
});
test('payment retries retain the outcome and prefer the persisted server result', () => {
  assert.equal(recoveryOutcome({ payment_status: null }, 'failure'), 'failure');
  assert.equal(recoveryOutcome({ payment_status: 'SUCCEEDED' }, 'failure'), 'success');
  assert.equal(recoveryOutcome({ payment_status: 'FAILED' }, 'success'), 'failure');
  assert.equal(recoveryOutcome({}, null), null);
});
