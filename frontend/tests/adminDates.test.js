import test from 'node:test';
import assert from 'node:assert/strict';
import {
  fromVietnamInput,
  periodLabel,
  reportRange,
  vietnamInput,
  vietnamToday,
} from '../src/lib/adminDates.js';

test('report date uses the store timezone at the UTC midnight boundary', () => {
  assert.equal(vietnamToday(new Date('2026-11-15T16:59:59Z')), '2026-11-15');
  assert.equal(vietnamToday(new Date('2026-11-15T17:00:00Z')), '2026-11-16');
});
test('weekly default begins on Monday, monthly and yearly ranges use calendar boundaries', () => {
  const now = new Date('2026-11-16T10:00:00Z');
  const week = reportRange('week', now);
  assert.equal(new Date(week.start_date + 'T00:00:00Z').getUTCDay(), 1);
  assert.equal(reportRange('month', now).start_date, '2025-12-01');
  assert.equal(reportRange('year', now).start_date, '2022-01-01');
  assert.equal(periodLabel('2025-12-29', 'week'), 'Tuần 29/12/2025');
});
test('coupon input always represents Vietnam time, independently of the browser timezone', () => {
  assert.equal(fromVietnamInput('2026-11-16T00:00'), '2026-11-15T17:00:00.000Z');
  assert.equal(vietnamInput('2026-11-15T17:00:00Z'), '2026-11-16T00:00');
});
