export const CATEGORIES = ['Góc làm việc', 'Đồ dùng hằng ngày', 'Không gian sống'];

export function cents(value) {
  const match = String(value).match(/^(\d+)(?:\.(\d{1,2}))?$/);
  if (!match) throw new Error('Invalid monetary amount');
  return BigInt(match[1]) * 100n + BigInt((match[2] || '').padEnd(2, '0'));
}

export function formatCents(value) {
  const whole = value / 100n,
    fraction = value % 100n;
  return `${whole.toLocaleString('vi-VN')}${fraction ? ',' + fraction.toString().padStart(2, '0') : ''}\u00a0₫`;
}

export function money(value) {
  try {
    const raw = String(value),
      negative = raw.startsWith('-'),
      amount = cents(negative ? raw.slice(1) : raw);
    return (negative && amount !== 0n ? '−' : '') + formatCents(amount);
  } catch {
    return '—';
  }
}

export function lineMoney(price, quantity) {
  return formatCents(cents(price) * BigInt(quantity));
}

export function date(value) {
  return new Date(value).toLocaleDateString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    timeZone: 'Asia/Ho_Chi_Minh',
  });
}

export const ORDER_STATES = {
  CHECKOUT_PENDING: ['Đang xác nhận hàng', 'waiting'],
  PENDING_PAYMENT: ['Chờ thanh toán', 'waiting'],
  CHECKOUT_FAILED: ['Không đủ điều kiện đặt hàng', 'muted'],
  CANCEL_PENDING: ['Đang xác nhận hủy', 'waiting'],
  CANCELLED: ['Đã hủy', 'muted'],
  PAYMENT_PENDING: ['Đang xác nhận thanh toán', 'waiting'],
  PAYMENT_CONFIRMING: ['Đang hoàn tất đơn', 'waiting'],
  PAYMENT_RELEASING: ['Đang hoàn lại hàng', 'waiting'],
  PAID: ['Đã thanh toán', 'success'],
  PAYMENT_FAILED: ['Thanh toán chưa thành công', 'failed'],
};

export function confirmedPaid(order) {
  return order.status === 'PAID' && order.payment_status === 'SUCCEEDED';
}

export function recoveryOutcome(order, saved) {
  if (order.payment_status === 'SUCCEEDED') return 'success';
  if (order.payment_status === 'FAILED') return 'failure';
  return saved || null;
}

export const FULFILLMENT_STATES = {
  UNFULFILLED: 'Chờ xử lý',
  PACKING: 'Đang đóng gói',
  SHIPPED: 'Đang giao hàng',
  DELIVERED: 'Đã giao hàng',
};
