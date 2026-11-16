import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Package, RefreshCw } from 'lucide-react';
import { useStore } from '../Store';
import { errorText, request } from '../lib/api';
import { date, lineMoney, money, ORDER_STATES } from '../lib/format';
import { save } from '../lib/storage';
import { Button, EmptyState } from '../components/UI';

export default function Orders() {
  const store = useStore();
  const [orders, setOrders] = useState([]), [loading, setLoading] = useState(false), [error, setError] = useState(''), [busy, setBusy] = useState(null), [more, setMore] = useState(false);
  async function fetchOrders(append = false) {
    if (!store.session) return; setLoading(true); setError('');
    try { const page = await request(`/orders?limit=20&offset=${append ? orders.length : 0}`, { token: store.session.token }); setOrders(append ? [...orders, ...page] : page); setMore(page.length === 20); }
    catch (error) { setError(errorText(error)); if (error.status === 401) store.report(error); }
    finally { setLoading(false); }
  }
  useEffect(() => { if (store.session) fetchOrders(); else setOrders([]); }, [store.session?.user.id, store.orderVersion]);
  async function cancel(order) {
    setBusy(order.id); setError('');
    try { const result = await request(`/orders/${order.id}/cancel`, { method: 'POST', token: store.session.token }); setOrders(old => old.map(item => item.id === result.id ? result : item)); store.refreshProducts(); if (result.status === 'CANCELLED') store.notify('Đơn đã được hủy và hàng đã được trả lại.'); }
    catch (error) { await fetchOrders(); setError(errorText(error)); }
    finally { setBusy(null); }
  }
  async function resume(order) {
    setBusy(order.id); setError('');
    try { const result = await request(`/orders/${order.id}/retry-checkout`, { method: 'POST', token: store.session.token, body: {} });
      if (result.status === 'PENDING_PAYMENT') { save(`checkout:${store.session.user.id}`, null); store.setPaymentOrder(result); }
      store.refreshOrders(); store.refreshProducts();
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(null); }
  }
  if (!store.session) return <main className="shell account-page"><EmptyState title="Những món đồ đang chờ bạn." action={<Button onClick={store.openAuth}>Đăng nhập để xem đơn <ArrowRight size={16}/></Button>}>Đăng nhập để xem và tiếp tục những đơn hàng của riêng bạn.</EmptyState></main>;
  return <main className="shell orders-page"><Link className="back-link" to="/"><ArrowLeft size={15}/>Trở lại cửa hàng</Link><div className="section-heading"><div><p className="eyebrow">GÓC NHỎ CỦA BẠN</p><h1>Đơn hàng của tôi</h1><p className="muted">Mọi lựa chọn của bạn, gọn gàng ở đây.</p></div><Button variant="outline" busy={loading} onClick={() => fetchOrders()}><RefreshCw size={15}/>Làm mới</Button></div>{error && <p className="form-error" role="alert">{error}</p>}
    {loading && !orders.length ? <p className="page-loading">Đang xem lại các đơn hàng…</p> : !orders.length ? <EmptyState title="Chưa có món đồ nào lên đường." action={<Link to="/" className="button button-primary">Ghé cửa hàng <ArrowRight size={16}/></Link>}>Khi bạn đặt đơn đầu tiên, mọi thông tin sẽ được lưu ở đây.</EmptyState> : <div className="order-list">{orders.map(order => {
      const state = ORDER_STATES[order.status] || ['Đang xử lý', 'waiting'];
      const canPay = ['PENDING_PAYMENT', 'PAYMENT_PENDING', 'PAYMENT_CONFIRMING', 'PAYMENT_RELEASING'].includes(order.status);
      const canCancel = ['PENDING_PAYMENT', 'CANCEL_PENDING'].includes(order.status);
      return <article className="order-card" key={order.id}><div className="order-card-header"><div className="order-heading"><Package size={19}/><b>#{order.id.slice(0, 8).toUpperCase()}</b><span>{date(order.created_at)}</span></div><span className={`status-tag status-${state[1]}`}>{state[0]}</span></div><div className="order-lines">{order.items.map(item => <div key={item.product_id}><Link to={`/san-pham/${item.product_id}`}>{item.product_name}<small>{item.quantity} × {money(item.unit_price)}</small></Link><b>{lineMoney(item.unit_price, item.quantity)}</b></div>)}</div>{Number(order.discount_amount || 0) > 0 && <p className="order-discount-note">Mã {order.coupon_code} · Đã giảm {money(order.discount_amount)} trên tiền hàng {money(order.subtotal_amount)}</p>}<div className="order-card-footer"><div><span>Tổng cộng</span><strong>{money(order.total_amount)}</strong></div><div className="order-actions">{canCancel && <Button variant="ghost" busy={busy === order.id} onClick={() => cancel(order)}>{order.status === 'CANCEL_PENDING' ? 'Thử xác nhận hủy' : 'Hủy đơn'}</Button>}{order.status === 'CHECKOUT_PENDING' && <Button busy={busy === order.id} onClick={() => resume(order)}>Thử xác nhận lại <RefreshCw size={15}/></Button>}{canPay && <Button onClick={() => store.setPaymentOrder(order)}>{order.status === 'PENDING_PAYMENT' ? 'Thanh toán thử' : 'Tiếp tục xác nhận'}<ArrowRight size={15}/></Button>}{order.status === 'PAID' && order.payment_status === 'SUCCEEDED' && <Link className="text-link" to={`/san-pham/${order.items[0].product_id}`}>Viết đánh giá <ArrowRight size={15}/></Link>}</div></div></article>;
    })}</div>}{more && <div className="load-more"><Button variant="outline" busy={loading} onClick={() => fetchOrders(true)}>Xem thêm đơn hàng</Button></div>}
  </main>;
}
