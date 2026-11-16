import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, CreditCard, Package, X } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { confirmedPaid, lineMoney, money, ORDER_STATES, recoveryOutcome } from '../lib/format';
import { load, save } from '../lib/storage';
import { Button, Dialog } from './UI';

export default function PaymentDialog() {
  const store = useStore(), initial = store.paymentOrder;
  const [order, setOrder] = useState(initial), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const saved = load(`payment:${initial.id}`);
  const fixedOutcome = recoveryOutcome(order, saved);
  const [outcome, setOutcome] = useState(fixedOutcome || 'success');
  const paid = confirmedPaid(order), failed = order.status === 'PAYMENT_FAILED' && order.payment_status === 'FAILED';
  const state = ORDER_STATES[order.status] || ['Đang chờ xác nhận', 'waiting'];
  async function pay() {
    if (busy || !store.session) return;
    setBusy(true); setError('');
    const selected = recoveryOutcome(order, load(`payment:${order.id}`)) || outcome;
    save(`payment:${order.id}`, selected);
    try {
      const result = await request(`/orders/${order.id}/pay`, { method: 'POST', token: store.session.token, body: { outcome: selected } });
      setOrder(result); store.refreshOrders(); store.refreshProducts();
      if (!confirmedPaid(result) && !(result.status === 'PAYMENT_FAILED' && result.payment_status === 'FAILED')) {
        setError('Đơn đang chờ xác nhận. Bạn có thể thử lại với cùng lựa chọn.');
      }
    } catch (error) {
      setError(errorText(error)); if (error.status === 401) store.report(error);
      try { const latest = await request(`/orders/${order.id}`, { token: store.session.token }); setOrder(latest); } catch { /* Keep the prior known state. */ }
      store.refreshOrders();
    } finally { setBusy(false); }
  }
  return <Dialog title={paid ? 'Món đồ đã có chủ mới.' : failed ? 'Chưa hoàn tất thanh toán.' : 'Một bước nhỏ nữa thôi.'} onClose={() => store.setPaymentOrder(null)} className="payment-dialog">
    {paid || failed ? <div className="payment-result"><div className={`result-icon${failed ? ' result-failed' : ''}`}>{paid ? <Check size={32}/> : <X size={30}/>}</div><span className={`status-tag status-${state[1]}`}>{state[0]}</span><p>{paid ? 'Đơn hàng đã được xác nhận thanh toán trong phiên trải nghiệm. Cảm ơn bạn đã ghé Mộc.' : 'Lần thanh toán thử này không thành công. Phần hàng đã giữ được trả lại; bạn có thể đặt một đơn mới khi sẵn sàng.'}</p><div className="payment-total"><span>Mã đơn #{order.id.slice(0, 8).toUpperCase()}</span><strong>{money(order.total_amount)}</strong></div><Link className="button button-primary full-width" to="/don-hang" onClick={() => store.setPaymentOrder(null)}>Xem đơn hàng <ArrowRight size={17}/></Link>{paid && store.cart.length > 0 && <button className="subtle-link clear-after-payment" disabled={store.cartBusy} onClick={store.clearCart}>Dọn toàn bộ giỏ hàng</button>}</div>
      : <><div className="payment-intro"><CreditCard size={25} strokeWidth={1.4}/><div><b>Thanh toán thử nghiệm</b><p>Không thu tiền thật. Chọn kết quả để trải nghiệm luồng mua hàng.</p></div></div><div className="checkout-lines">{order.items.map(item => <div key={item.product_id}><span>{item.product_name}<small>Số lượng {item.quantity}</small></span><b>{lineMoney(item.unit_price, item.quantity)}</b></div>)}</div>{Number(order.discount_amount || 0) > 0 && <div className="order-money-breakdown"><p><span>Tiền hàng</span><span>{money(order.subtotal_amount)}</span></p><p className="discount-line"><span>Giảm giá · {order.coupon_code}</span><span>−{money(order.discount_amount)}</span></p></div>}<div className="payment-total"><span>Tổng thanh toán</span><strong>{money(order.total_amount)}</strong></div>
        <fieldset className="payment-options"><legend>Kết quả thử nghiệm</legend>{[['success', 'Thành công'], ['failure', 'Thất bại']].map(([value, label]) => <label key={value} className={outcome === value ? 'selected' : ''}><input type="radio" name="payment-outcome" value={value} checked={outcome === value} disabled={busy || Boolean(fixedOutcome)} onChange={() => setOutcome(value)}/>{label}</label>)}</fieldset>
        {order.status !== 'PENDING_PAYMENT' && <p className="pending-note">{state[0]}. Tiếp tục với lựa chọn của lần thử trước để kiểm tra kết quả.</p>}{error && <p className="form-error" role="alert">{error}</p>}<Button className="full-width" busy={busy} onClick={pay}>{order.status === 'PENDING_PAYMENT' && !saved ? 'Xác nhận thanh toán' : 'Tiếp tục xác nhận'}<ArrowRight size={17}/></Button><p className="form-footnote">Bạn có thể xem lại đơn này trong mục Đơn hàng.</p></>}
  </Dialog>;
}
