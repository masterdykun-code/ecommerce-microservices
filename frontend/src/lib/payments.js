export function vnpayRedirect(value) {
  const url = new URL(value);
  if (
    url.protocol !== 'https:' ||
    !['sandbox.vnpayment.vn', 'sandbox.vnpaytest.vn'].includes(url.host) ||
    url.pathname !== '/paymentv2/vpcpay.html' ||
    url.username ||
    url.password
  ) {
    throw new Error('Địa chỉ thanh toán không hợp lệ.');
  }
  return url.href;
}

export function paymentReference(search) {
  const params = new URLSearchParams(search);
  const value = params.get('ref') || params.get('vnp_TxnRef') || '';
  return /^[a-f0-9]{32}$/.test(value) ? value : null;
}
