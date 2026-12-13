import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, CreditCard, RefreshCw, ShieldCheck, X } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { confirmedPaid, lineMoney, money } from '../lib/format';
import { vnpayRedirect } from '../lib/payments';
import { Button, Dialog } from './UI';

export function VnpayPaymentDialog({ configured }) {
  const store = useStore();
  return (
    <Dialog
      title="Thanh toán cùng Mộc"
      onClose={() => store.setPaymentOrder(null)}
      className="payment-dialog"
    >
      <VnpayPayment
        initialOrder={store.paymentOrder}
        configured={configured}
        onLeave={() => store.setPaymentOrder(null)}
      />
    </Dialog>
  );
}

export default function VnpayPayment({ initialOrder, configured = true, onLeave }) {
  const store = useStore(),
    token = store.session?.token;
  const [order, setOrder] = useState(initialOrder),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const inFlight = useRef(false),
    active = useRef(true);
  const paid = confirmedPaid(order),
    failed = order.status === 'PAYMENT_FAILED' && order.payment_status === 'FAILED';
  const closed = ['CANCELLED', 'CANCEL_PENDING', 'CHECKOUT_FAILED'].includes(order.status);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, [order.id, token]);

  function update(result) {
    if (!active.current) return;
    setOrder(result);
    store.refreshOrders();
    store.refreshProducts();
    if (confirmedPaid(result)) store.refreshCart().catch(store.report);
  }
  async function sync() {
    if (inFlight.current || !token) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      update(
        await request(`/orders/${order.id}/payment-sync`, { method: 'POST', token, body: {} }),
      );
    } catch (failure) {
      if (active.current) setError(errorText(failure));
    } finally {
      inFlight.current = false;
      if (active.current) setBusy(false);
    }
  }
  async function pay() {
    if (inFlight.current || !token) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await request(`/orders/${order.id}/payment-session`, {
        method: 'POST',
        token,
        body: {},
      });
      if (result.payment_url && result.status === 'PENDING')
        window.location.assign(vnpayRedirect(result.payment_url));
      else {
        const current = await request(`/orders/${order.id}/payment-sync`, {
          method: 'POST',
          token,
          body: {},
        });
        update(current);
        if (active.current && result.status === 'PENDING' && current.status === 'PAYMENT_PENDING')
          setError(
            'Đã hết thời gian mở phiên VNPAY. Mộc vẫn đang kiểm tra giao dịch này. Nếu bạn đã thanh toán, hãy đợi kết quả cho đơn hiện tại.',
          );
      }
    } catch (failure) {
      if (active.current) setError(errorText(failure));
    } finally {
      inFlight.current = false;
      if (active.current) setBusy(false);
    }
  }
  useEffect(() => {
    const pending =
      ['PAYMENT_PENDING', 'PAYMENT_CONFIRMING', 'PAYMENT_RELEASING'].includes(order.status) ||
      (confirmedPaid(order) && order.cart_cleanup_status === 'PENDING');
    if (!pending || !token) return;
    let attempts = 0;
    const timer = setInterval(() => {
      if (++attempts > 40) clearInterval(timer);
      else sync();
    }, 3000);
    return () => clearInterval(timer);
  }, [order.id, order.status, order.cart_cleanup_status, token]);

  if (paid || failed || closed)
    return (
      <div className="payment-result">
        <div className={`result-icon${!paid ? ' result-failed' : ''}`}>
          {paid ? <Check size={30} /> : <X size={30} />}
        </div>
        <h2>
          {paid
            ? 'Thanh toán đã được xác nhận.'
            : failed
              ? 'Thanh toán chưa thành công.'
              : 'Đơn hàng đã dừng.'}
        </h2>
        <p>
          {paid
            ? 'Mộc đã ghi nhận kết quả thanh toán. Bạn có thể theo dõi quá trình chuẩn bị và giao hàng trong mục Đơn hàng.'
            : failed
              ? 'Cổng thanh toán đã xác nhận giao dịch thất bại. Hàng được trả lại kho; giỏ hàng của bạn được giữ để đặt lại.'
              : 'Bạn có thể quay lại cửa hàng để chọn và đặt một đơn mới.'}
        </p>
        <div className="payment-total">
          <span>Đơn #{order.id.slice(0, 8).toUpperCase()}</span>
          <strong>{money(order.total_amount)}</strong>
        </div>
        {paid && (
          <p className="payment-cart-note">
            {order.cart_cleanup_status === 'APPLIED'
              ? 'Giỏ hàng đã được cập nhật.'
              : 'Giỏ hàng đang được đồng bộ tự động.'}
          </p>
        )}
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <Link className="button button-primary full-width" to="/don-hang" onClick={onLeave}>
          Xem đơn hàng <ArrowRight size={17} />
        </Link>
      </div>
    );

  const processing = order.status !== 'PENDING_PAYMENT';
  return (
    <div className="vnpay-payment">
      <div className="vnpay-method">
        <span className="vnpay-method-icon">
          <CreditCard size={26} strokeWidth={1.5} />
        </span>
        <div>
          <strong>VNPAY</strong>
          <p>Cổng thanh toán ngân hàng</p>
        </div>
        <span className="vnpay-sandbox">Sandbox</span>
      </div>
      <p className="vnpay-test-note">
        Môi trường thử nghiệm cho đồ án. Dùng thông tin thanh toán thử do VNPAY cung cấp.
      </p>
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
      {!configured && (
        <p className="form-error" role="alert">
          VNPAY Sandbox chưa được cấu hình. Quản trị cần điền thông tin kết nối trước khi thanh
          toán.
        </p>
      )}
      {processing && (
        <p className="pending-note" role="status">
          Đang chờ xác nhận từ cổng thanh toán. Hệ thống tự kiểm tra kết quả; đóng trang không làm
          mất đơn hàng.
        </p>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {['PENDING_PAYMENT', 'PAYMENT_PENDING'].includes(order.status) && (
        <Button className="full-width" busy={busy} disabled={!configured} onClick={pay}>
          {processing ? 'Mở lại VNPAY' : 'Thanh toán qua VNPAY'}
          <ArrowRight size={17} />
        </Button>
      )}
      {processing && (
        <Button className="full-width vnpay-check" variant="outline" busy={busy} onClick={sync}>
          <RefreshCw size={15} />
          Kiểm tra kết quả
        </Button>
      )}
      <p className="vnpay-security">
        <ShieldCheck size={16} />
        Kết quả được xác thực tại máy chủ.
      </p>
    </div>
  );
}
