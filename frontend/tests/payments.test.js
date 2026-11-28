import test from 'node:test';
import assert from 'node:assert/strict';
import { money } from '../src/lib/format.js';
import { paymentReference, vnpayRedirect } from '../src/lib/payments.js';

test('only the VNPAY sandbox checkout origin is accepted', () => {
  assert.equal(
    vnpayRedirect('https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?vnp_TxnRef=test'),
    'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html?vnp_TxnRef=test',
  );
  for (const value of [
    'javascript:alert(1)',
    'https://evil.example/pay',
    'https://sandbox.vnpayment.vn.evil.example/paymentv2/vpcpay.html',
    'https://user@sandbox.vnpayment.vn/paymentv2/vpcpay.html',
    'http://sandbox.vnpayment.vn/paymentv2/vpcpay.html',
  ])
    assert.throws(() => vnpayRedirect(value));
});

test('return page extracts only a validated reference and never uses success flags', () => {
  const ref = '1234567890abcdef1234567890abcdef';
  assert.equal(paymentReference('?vnp_TxnRef=' + ref + '&vnp_ResponseCode=00'), ref);
  assert.equal(paymentReference('?ref=' + ref), ref);
  assert.equal(paymentReference('?vnp_ResponseCode=00'), null);
  assert.equal(paymentReference('?vnp_TxnRef=<script>'), null);
});

test('net refunds display negative money without rounding large amounts', () => {
  assert.match(money('-690000.00'), /^−690[.\s]000/);
  assert.equal(money('-0.00').startsWith('−'), false);
});
