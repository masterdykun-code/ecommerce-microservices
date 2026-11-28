function minorUnits(value) {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(String(value));
  if (!match) return null;
  return BigInt(match[1]) * 100n + BigInt((match[2] || '').padEnd(2, '0'));
}
export function sameAmount(left, right) {
  const a = minorUnits(left),
    b = minorUnits(right);
  return a !== null && b !== null && a === b;
}
export function comparePayment(order, payment) {
  if (!order || !payment) return { kind: 'unknown', message: 'Chưa đủ dữ liệu để đối chiếu.' };
  if (
    order.id !== payment.order_id ||
    order.customer_id !== payment.customer_id ||
    order.currency !== payment.currency ||
    !sameAmount(order.total_amount, payment.amount) ||
    (order.payment_id && order.payment_id !== payment.id)
  ) {
    return {
      kind: 'mismatch',
      message: 'Thông tin giao dịch và đơn không khớp. Cần kiểm tra trước khi đồng bộ.',
    };
  }
  if (
    (order.status === 'PAID' &&
      (payment.status !== 'SUCCEEDED' ||
        order.payment_status !== 'SUCCEEDED' ||
        !order.payment_id)) ||
    (order.status === 'PAYMENT_FAILED' &&
      (payment.status !== 'FAILED' || order.payment_status !== 'FAILED'))
  ) {
    return {
      kind: 'mismatch',
      message: 'Kết quả thanh toán và trạng thái cuối của đơn đang mâu thuẫn.',
    };
  }
  if (['PAYMENT_PENDING', 'PAYMENT_CONFIRMING', 'PAYMENT_RELEASING'].includes(order.status)) {
    return {
      kind: 'waiting',
      message:
        payment.status === 'PENDING'
          ? 'Cổng thanh toán chưa xác nhận kết quả cuối.'
          : 'Đã có kết quả từ cổng; đơn đang chờ hoàn tất đồng bộ.',
    };
  }
  return {
    kind: 'matched',
    message: 'Mã đơn, chủ đơn, số tiền và trạng thái thanh toán khớp nhau.',
  };
}
export function paymentDateRange(start, end) {
  function valid(value) {
    return (
      /^\d{4}-\d{2}-\d{2}$/.test(value) &&
      !Number.isNaN(Date.parse(value)) &&
      new Date(value + 'T00:00:00Z').toISOString().slice(0, 10) === value
    );
  }
  if ((start && !valid(start)) || (end && !valid(end)) || (start && end && start > end))
    throw new Error('Khoảng ngày không hợp lệ.');
  const result = {};
  if (start) result.since = new Date(start + 'T00:00:00+07:00').toISOString();
  if (end) result.until = new Date(Date.parse(end + 'T00:00:00+07:00') + 86400000).toISOString();
  return result;
}

export function reconciliationTime(value) {
  return new Date(value).toLocaleString('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}
