import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, CreditCard, X } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import {
  confirmedPaid,
  date,
  lineMoney,
  money,
  ORDER_STATES,
  recoveryOutcome,
} from '../lib/format';
import { load, save } from '../lib/storage';
import { Button, Dialog } from './UI';

export default function DemoPaymentDialog() {
  const store = useStore(),
    initial = store.paymentOrder;
  const [order, setOrder] = useState(initial),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const saved = load(`payment:${initial.id}`);
  const fixedOutcome = recoveryOutcome(order, saved);
  const [outcome, setOutcome] = useState(fixedOutcome || 'success');
  const paid = confirmedPaid(order),
    failed = order.status === 'PAYMENT_FAILED' && order.payment_status === 'FAILED';
  const closed = ['CANCELLED', 'CANCEL_PENDING', 'CHECKOUT_FAILED'].includes(order.status);
  const state = ORDER_STATES[order.status] || ['Đang chờ xác nhận', 'waiting'];
  async function pay() {
    if (busy || !store.session) return;
    setBusy(true);
    setError('');
    const selected = recoveryOutcome(order, load(`payment:${order.id}`)) || outcome;
    save(`payment:${order.id}`, selected);
    try {
      const result = await request(`/orders/${order.id}/pay`, {
        method: 'POST',
        token: store.session.token,
        body: { outcome: selected },
      });
      setOrder(result);
      store.refreshOrders();
      store.refreshProducts();
      if (confirmedPaid(result)) {
        try {
          await store.refreshCart();
        } catch (cartError) {
          store.report(cartError);
        }
      }
      if (
        !confirmedPaid(result) &&
        !(result.status === 'PAYMENT_FAILED' && result.payment_status === 'FAILED')
      ) {
        setError('Đơn đang chờ xác nhận. Bạn có thể thử lại với cùng lựa chọn.');
      }
    } catch (error) {
      setError(errorText(error));
      if (error.status === 401) store.report(error);
      try {
        const latest = await request(`/orders/${order.id}`, { token: store.session.token });
        setOrder(latest);
      } catch {
        /* Keep the prior known state. */
      }
      store.refreshOrders();
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!paid || order.cart_cleanup_status !== 'PENDING' || !store.session) return;
    let cancelled = false,
      attempts = 0;
    const timer = setInterval(async () => {
      if (++attempts > 15) {
        clearInterval(timer);
        return;
      }
      try {
        const latest = await request(`/orders/${order.id}`, { token: store.session.token });
        if (!cancelled) setOrder(latest);
        if (latest.cart_cleanup_status === 'APPLIED') {
          clearInterval(timer);
          if (!cancelled) await store.refreshCart();
        }
      } catch {
        /* The paid state remains valid; the user can retry cart synchronization. */
      }
    }, 2000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [paid, order.cart_cleanup_status, order.id, store.session?.token]);
  return (
    <Dialog
      title={
        paid
          ? 'Món đồ đã có chủ mới.'
          : closed
            ? 'Đơn hàng đã dừng thanh toán.'
            : failed
              ? 'Chưa hoàn tất thanh toán.'
              : 'Một bước nhỏ nữa thôi.'
      }
      onClose={() => store.setPaymentOrder(null)}
      className="payment-dialog"
    >
      {paid || failed || closed ? (
        <div className="payment-result">
          <div className={`result-icon${!paid ? ' result-failed' : ''}`}>
            {paid ? <Check size={32} /> : <X size={30} />}
          </div>
          <span className={`status-tag status-${state[1]}`}>{state[0]}</span>
          <p>
            {closed
              ? order.status === 'CANCEL_PENDING'
                ? 'Đơn đang chờ xác nhận hủy và hoàn kho. Bạn có thể theo dõi trong mục Đơn hàng.'
                : order.cancellation_reason === 'EXPIRED'
                  ? 'Đơn đã hết thời gian giữ hàng. Bạn có thể đặt đơn mới để kiểm tra lại giá và tồn kho.'
                  : 'Đơn đã được hủy. Bạn có thể tiếp tục chọn sản phẩm trong cửa hàng.'
              : paid
                ? 'Đơn hàng đã được xác nhận thanh toán trong phiên trải nghiệm. Cảm ơn bạn đã ghé Mộc.'
                : 'Lần thanh toán thử này không thành công. Phần hàng đã giữ được trả lại; bạn có thể đặt một đơn mới khi sẵn sàng.'}
          </p>
          <div className="payment-total">
            <span>Mã đơn #{order.id.slice(0, 8).toUpperCase()}</span>
            <strong>{money(order.total_amount)}</strong>
          </div>
          <Link
            className="button button-primary full-width"
            to="/don-hang"
            onClick={() => store.setPaymentOrder(null)}
          >
            Xem đơn hàng <ArrowRight size={17} />
          </Link>
          {paid && (
            <p className="payment-cart-note">
              {order.cart_cleanup_status === 'APPLIED'
                ? 'Giỏ hàng đã cập nhật các sản phẩm vừa mua. Những món thêm sau đó được giữ lại.'
                : 'Thanh toán đã thành công. Giỏ hàng đang chờ cập nhật.'}
            </p>
          )}
          {paid && order.cart_cleanup_status === 'PENDING' && (
            <Button variant="outline" busy={busy} onClick={pay}>
              Thử cập nhật lại giỏ hàng
            </Button>
          )}
        </div>
      ) : (
        <>
          <div className="payment-intro">
            <CreditCard size={25} strokeWidth={1.4} />
            <div>
              <b>Thanh toán thử nghiệm</b>
              <p>Không thu tiền thật. Chọn kết quả để trải nghiệm luồng mua hàng.</p>
            </div>
          </div>
          <div className="checkout-lines">
            {order.items.map((item) => (
              <div key={item.product_id}>
                <span>
                  {item.product_name}
                  <small>Số lượng {item.quantity}</small>
                </span>
                <b>{lineMoney(item.unit_price, item.quantity)}</b>
              </div>
            ))}
          </div>
          {Number(order.discount_amount || 0) > 0 && (
            <div className="order-money-breakdown">
              <p>
                <span>Tiền hàng</span>
                <span>{money(order.subtotal_amount)}</span>
              </p>
              <p className="discount-line">
                <span>Giảm giá · {order.coupon_code}</span>
                <span>−{money(order.discount_amount)}</span>
              </p>
            </div>
          )}
          <div className="payment-total">
            <span>Tổng thanh toán</span>
            <strong>{money(order.total_amount)}</strong>
          </div>
          {order.status === 'PENDING_PAYMENT' && order.checkout_expires_at && (
            <p className="muted">Hạn thanh toán: {date(order.checkout_expires_at)}</p>
          )}
          <fieldset className="payment-options">
            <legend>Kết quả thử nghiệm</legend>
            {[
              ['success', 'Thành công'],
              ['failure', 'Thất bại'],
            ].map(([value, label]) => (
              <label key={value} className={outcome === value ? 'selected' : ''}>
                <input
                  type="radio"
                  name="payment-outcome"
                  value={value}
                  checked={outcome === value}
                  disabled={busy || Boolean(fixedOutcome)}
                  onChange={() => setOutcome(value)}
                />
                {label}
              </label>
            ))}
          </fieldset>
          {order.status !== 'PENDING_PAYMENT' && (
            <p className="pending-note">
              {state[0]}. Tiếp tục với lựa chọn của lần thử trước để kiểm tra kết quả.
            </p>
          )}
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <Button className="full-width" busy={busy} onClick={pay}>
            {order.status === 'PENDING_PAYMENT' && !saved
              ? 'Xác nhận thanh toán'
              : 'Tiếp tục xác nhận'}
            <ArrowRight size={17} />
          </Button>
          <p className="form-footnote">Bạn có thể xem lại đơn này trong mục Đơn hàng.</p>
        </>
      )}
    </Dialog>
  );
}
