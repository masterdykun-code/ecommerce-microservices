import { useEffect, useRef, useState } from 'react';
import { Mail } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { date } from '../lib/format';
import { Button } from './UI';
const kinds = {
  ORDER_PLACED: 'Xác nhận đặt hàng',
  PAYMENT_SUCCEEDED: 'Xác nhận thanh toán',
  PAYMENT_FAILED: 'Thanh toán thất bại',
  ORDER_CANCELLED: 'Hủy đơn',
  ORDER_SHIPPED: 'Đã gửi hàng',
  ORDER_DELIVERED: 'Đã giao hàng',
  RETURN_REQUESTED: 'Yêu cầu hủy / trả hàng',
  RETURN_APPROVED: 'Duyệt yêu cầu',
  REFUND_SUCCEEDED: 'Hoàn tiền',
};
const states = {
  PENDING: 'Chờ gửi',
  SENDING: 'Đang gửi',
  SENT: 'Đã gửi tới SMTP',
  DEAD: 'Cần xử lý',
  HELD: 'Đã giữ lại, không gửi',
};
export default function NotificationLog({ orderId, initialRows }) {
  const { session } = useStore();
  const [rows, setRows] = useState(initialRows || []),
    [note, setNote] = useState(''),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [message, setMessage] = useState('');
  const sequence = useRef(0),
    inFlight = useRef(false);
  useEffect(() => {
    const version = ++sequence.current;
    if (initialRows !== undefined) setRows(initialRows);
    else
      request(`/orders/admin/${orderId}/reconciliation`, { token: session.token })
        .then((result) => {
          if (version === sequence.current) setRows(result.notifications);
        })
        .catch((failure) => {
          if (version === sequence.current) setError(errorText(failure));
        });
    return () => {
      sequence.current++;
    };
  }, [orderId, initialRows, session.token]);
  async function retry(row) {
    if (inFlight.current) return;
    if (note.trim().length < 5) {
      setError('Nhập lý do ít nhất 5 ký tự để gửi lại email.');
      return;
    }
    const version = sequence.current;
    inFlight.current = true;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const updated = await request(`/orders/admin/notifications/${row.id}/retry`, {
        method: 'POST',
        token: session.token,
        body: { note: note.trim() },
      });
      if (version === sequence.current) {
        setRows((previous) => previous.map((item) => (item.id === updated.id ? updated : item)));
        setMessage('Đã đưa email vào hàng đợi thử lại.');
      }
    } catch (failure) {
      if (version === sequence.current) setError(errorText(failure));
    } finally {
      inFlight.current = false;
      if (version === sequence.current) setBusy(false);
    }
  }
  return (
    <section className="reconciliation-events notification-log">
      <h3>
        <Mail size={16} />
        Email giao dịch
      </h3>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {message && (
        <p className="reconciliation-message" role="status">
          {message}
        </p>
      )}
      {rows.length ? (
        <ul>
          {rows.map((row) => (
            <li key={row.id}>
              <div>
                <strong>{kinds[row.kind] || row.kind}</strong>
                <small>
                  {states[row.status]} · {row.attempts} lượt
                  {row.sent_at ? ' · ' + date(row.sent_at) : ''}
                </small>
                {row.last_error && (
                  <small className="reconciliation-warning">{row.last_error}</small>
                )}
              </div>
              {row.status === 'DEAD' && (
                <Button variant="outline" busy={busy} onClick={() => retry(row)}>
                  Thử gửi lại
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">Chưa có email giao dịch được ghi nhận cho đơn này.</p>
      )}
      {rows.some((row) => row.status === 'DEAD') && (
        <label className="notification-retry-note">
          Lý do gửi lại
          <textarea
            aria-label="Lý do gửi lại email"
            rows={2}
            minLength={5}
            maxLength={300}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Ghi lại nguyên nhân và cách đã xử lý…"
          />
        </label>
      )}
    </section>
  );
}
