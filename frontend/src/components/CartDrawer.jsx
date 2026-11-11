import { useState } from 'react';
import { ArrowRight, ShoppingBag, Trash2 } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { cents, formatCents, lineMoney, money } from '../lib/format';
import { load, save } from '../lib/storage';
import { Button, Dialog, EmptyState, ProductImage, Quantity } from './UI';

export default function CartDrawer() {
  const store = useStore();
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const total = store.cart.reduce((sum, row) => row.product ? sum + cents(row.product.price) * BigInt(row.quantity) : sum, 0n);
  const missing = store.cart.some(row => !row.product), count = store.cart.reduce((sum, row) => sum + row.quantity, 0);
  const pending = store.session && load(`checkout:${store.session.user.id}`);
  async function checkout() {
    if (!store.session || busy) return;
    setBusy(true); setError('');
    const storageKey = `checkout:${store.session.user.id}`;
    const attempt = load(storageKey) || { key: crypto.randomUUID(), createdAt: Date.now() };
    save(storageKey, attempt);
    try {
      const order = await request('/orders/checkout', { method: 'POST', token: store.session.token, body: {}, headers: { 'Idempotency-Key': attempt.key } });
      if (order.status !== 'PENDING_PAYMENT') throw new Error('Unexpected checkout state');
      save(storageKey, null); store.refreshOrders(); store.refreshProducts(); store.setCartOpen(false); store.setPaymentOrder(order);
    } catch (error) {
      if (error.orderId) save(storageKey, { ...attempt, orderId: error.orderId });
      if (error.status === 409 && (!error.orderStatus || error.orderStatus === 'CHECKOUT_FAILED' || error.orderStatus === 'CANCELLED')) save(storageKey, null);
      if (error.status === 401) store.report(error);
      setError(errorText(error)); store.refreshProducts();
    } finally { setBusy(false); }
  }
  return <Dialog title={`Giỏ hàng của bạn (${count})`} onClose={() => store.setCartOpen(false)} className="cart-drawer">
    {store.cart.length ? <><div className="cart-lines">{store.cart.map(row => <div className="cart-line" key={row.product_id}><ProductImage product={row.product || { name: 'Sản phẩm không còn bán' }}/><div className="cart-line-info"><span className="eyebrow">{row.product?.category || 'Sản phẩm không còn bán'}</span><h3>{row.product?.name || `Sản phẩm #${row.product_id}`}</h3><p>{row.product ? money(row.product.price) : 'Vui lòng bỏ món này khỏi giỏ.'}</p><Quantity value={row.quantity} max={Math.max(row.quantity, row.product?.stock || 0)} disabled={store.cartBusy || busy} onChange={q => store.changeQuantity(row.product_id, q)}/></div><div className="cart-line-end"><button className="icon-button" aria-label={`Xóa ${row.product?.name || 'sản phẩm'} khỏi giỏ`} disabled={store.cartBusy || busy} onClick={() => store.changeQuantity(row.product_id, 0)}><Trash2 size={16}/></button><b>{row.product ? lineMoney(row.product.price, row.quantity) : '—'}</b></div></div>)}</div>
      <div className="cart-summary"><div><span>Tạm tính</span><strong>{formatCents(total)}</strong></div><p>Giá và số hàng sẽ được xác nhận khi đặt đơn.</p>{pending && <p className="pending-note">Một lần đặt hàng đang chờ xác nhận. Tiếp tục để kiểm tra đơn này trước nhé.</p>}{error && <p className="form-error" role="alert">{error}</p>}<Button className="full-width" onClick={checkout} disabled={store.cartBusy || missing} busy={busy}>{pending ? 'Thử xác nhận lại đơn' : 'Tiếp tục đặt hàng'}<ArrowRight size={17}/></Button><button className="cart-continue" onClick={() => store.setCartOpen(false)}>Mình chọn thêm một chút</button></div></>
      : <EmptyState title="Giỏ còn trống một chút.">Ghé cửa hàng, biết đâu có một món đồ hợp với bạn.<Button onClick={() => store.setCartOpen(false)} variant="outline">Tiếp tục khám phá <ArrowRight size={16}/></Button></EmptyState>}
  </Dialog>;
}
