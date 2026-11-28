import test from 'node:test';
import assert from 'node:assert/strict';
import { parseRetryAfter } from '../src/lib/retryAfter.js';

test('Retry-After handles numeric waits and an HTTP date without treating invalid values as immediate retries', () => {
  const now = Date.parse('2026-11-28T09:00:00Z');
  assert.equal(parseRetryAfter('60', now), 60);
  assert.equal(parseRetryAfter('3600', now), 3600);
  assert.equal(parseRetryAfter('Sat, 28 Nov 2026 09:02:00 GMT', now), 120);
  assert.equal(parseRetryAfter('Sat, 28 Nov 2026 08:00:00 GMT', now), 0);
  for (const value of [null, '', '-5', 'NaN', 'later', '1.5'])
    assert.equal(parseRetryAfter(value, now), null);
});
