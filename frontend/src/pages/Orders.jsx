import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Clock3,
  MapPin,
  Package,
  RefreshCw,
  Truck,
} from 'lucide-react';
import { useStore } from '../Store';
import { errorText, request } from '../lib/api';
import {
  confirmedPaid,
  date,
  lineMoney,
  money,
  ORDER_STATES,
  FULFILLMENT_STATES,
} from '../lib/format';
import { save } from '../lib/storage';
import { Button, EmptyState, ProductImage } from '../components/UI';
import OrderFollowup from '../components/OrderFollowup';

const stages = [
  ['UNFULFILLED', 'Chờ xử lý'],
  ['PACKING', 'Đóng gói'],
  ['SHIPPED', 'Đang giao'],
  ['DELIVERED', 'Đã giao'],
];
function DeliveryProgress({ status }) {
  const current = Math.max(
    0,
    stages.findIndex(([key]) => key === status),
  );
  return (
    <ol className="purchase-progress" aria-label="Tiến trình giao hàng">
      {stages.map(([key, label], index) => (
        <li
          key={key}
          className={index < current ? 'complete' : index === current ? 'current' : ''}
          aria-current={index === current ? 'step' : undefined}
        >
          <span className="purchase-step-dot" aria-hidden="true">
            {index < current && <Check size={10} />}
          </span>
          <span>{label}</span>
        </li>
      ))}
    </ol>
  );
}
export default function Orders() {
  const store = useStore();
  const [orders, setOrders] = useState([]),
    [loading, setLoading] = useState(false),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(null),
    [more, setMore] = useState(false);
  const [claims, setClaims] = useState([]);
  const loadSequence = useRef(0);
  const catalog = useMemo(
    () => new Map(store.products.map((product) => [product.id, product])),
    [store.products],
  );
  async function fetchOrders(append = false) {
    if (!store.session) return;
    const sequence = ++loadSequence.current;
    setLoading(true);
    setError('');
    try {
      const [page, returns] = await Promise.all([
        request(`/orders?limit=20&offset=${append ? orders.length : 0}`, {
          token: store.session.token,
        }),
        request('/orders/returns', { token: store.session.token }),
      ]);
      if (sequence !== loadSequence.current) return;
      setClaims(returns);
      setOrders(append ? [...orders, ...page] : page);
      setMore(page.length === 20);
    } catch (failure) {
      if (sequence !== loadSequence.current) return;
      setError(errorText(failure));
      if (failure.status === 401) store.report(failure);
    } finally {
      if (sequence === loadSequence.current) setLoading(false);
    }
  }
  useEffect(() => {
    if (store.session) fetchOrders();
    else setOrders([]);
    return () => {
      loadSequence.current += 1;
    };
  }, [store.session?.user.id, store.orderVersion]);
  async function cancel(order) {
    setBusy(order.id);
    setError('');
    try {
      const result = await request(`/orders/${order.id}/cancel`, {
        method: 'POST',
        token: store.session.token,
      });
      setOrders((old) => old.map((item) => (item.id === result.id ? result : item)));
      store.refreshProducts();
      if (result.status === 'CANCELLED') store.notify('Đơn đã được hủy và hàng đã được trả lại.');
    } catch (failure) {
      await fetchOrders();
      setError(errorText(failure));
    } finally {
      setBusy(null);
    }
  }
  async function resume(order) {
    setBusy(order.id);
    setError('');
    try {
      const result = await request(`/orders/${order.id}/retry-checkout`, {
        method: 'POST',
        token: store.session.token,
        body: {},
      });
      if (result.status === 'PENDING_PAYMENT') {
        save(`checkout:${store.session.user.id}`, null);
        store.setPaymentOrder(result);
      }
      store.refreshOrders();
      store.refreshProducts();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(null);
    }
  }
  if (store.restoring) return <main className="shell page-loading">Đang mở đơn hàng của bạn…</main>;
  if (!store.session)
    return (
      <main className="shell account-page">
        <EmptyState
          title="Những món đồ đang chờ bạn."
          action={
            <Button onClick={store.openAuth}>
              Đăng nhập để xem đơn <ArrowRight size={16} />
            </Button>
          }
        >
          Đăng nhập để xem và tiếp tục những đơn hàng của riêng bạn.
        </EmptyState>
      </main>
    );
  return (
    <main className="shell orders-page purchase-page">
      <Link className="back-link" to="/">
        <ArrowLeft size={15} />
        Trở lại cửa hàng
      </Link>
      <div className="section-heading purchase-page-heading">
        <div>
          <p className="eyebrow">GÓC NHỎ CỦA BẠN</p>
          <h1>Đơn hàng của tôi</h1>
          <p className="muted">Theo dõi những món đồ bạn đã chọn, từ lúc đặt đến khi nhận.</p>
        </div>
        <Button variant="outline" busy={loading} onClick={() => fetchOrders()}>
          <RefreshCw size={15} />
          Làm mới
        </Button>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {loading && !orders.length ? (
        <p className="page-loading">Đang xem lại các đơn hàng…</p>
      ) : !orders.length ? (
        <EmptyState
          title="Chưa có món đồ nào lên đường."
          action={
            <Link to="/" className="button button-primary">
              Ghé cửa hàng <ArrowRight size={16} />
            </Link>
          }
        >
          Đơn hàng đầu tiên của bạn sẽ được lưu ở đây.
        </EmptyState>
      ) : (
        <div className="order-list purchase-list">
          {orders.map((order) => {
            const state = ORDER_STATES[order.status] || ['Đang xử lý', 'waiting'],
              paid = confirmedPaid(order);
            const canPay = [
              'PENDING_PAYMENT',
              'PAYMENT_PENDING',
              'PAYMENT_CONFIRMING',
              'PAYMENT_RELEASING',
            ].includes(order.status);
            const canCancel = ['PENDING_PAYMENT', 'CANCEL_PENDING'].includes(order.status);
            return (
              <article
                className="order-card purchase-card"
                key={order.id}
                aria-label={'Đơn hàng ' + order.id.slice(0, 8).toUpperCase()}
              >
                <header className="purchase-header">
                  <div className="purchase-reference">
                    <span className="purchase-reference-icon">
                      <Package size={19} />
                    </span>
                    <div>
                      <h2>
                        Đơn hàng <span>#{order.id.slice(0, 8).toUpperCase()}</span>
                      </h2>
                      <p>Đặt ngày {date(order.created_at)}</p>
                    </div>
                  </div>
                  <span className={`status-tag status-${state[1]}`}>
                    <span className="purchase-status-dot" />
                    {state[0]}
                  </span>
                </header>
                <div className="purchase-body">
                  <div className="purchase-products">
                    <div className="purchase-items">
                      {order.items.map((item) => (
                        <div className="purchase-item" key={item.product_id}>
                          <Link className="purchase-product" to={`/san-pham/${item.product_id}`}>
                            <ProductImage
                              product={{ ...catalog.get(item.product_id), name: item.product_name }}
                              className="purchase-thumbnail"
                              loading="lazy"
                            />
                            <span>
                              <strong>{item.product_name}</strong>
                              <small>
                                Số lượng {item.quantity} <span aria-hidden="true">·</span>{' '}
                                {money(item.unit_price)} / sản phẩm
                              </small>
                            </span>
                          </Link>
                          <b className="purchase-line-price">
                            {lineMoney(item.unit_price, item.quantity)}
                          </b>
                        </div>
                      ))}
                    </div>
                    {paid ? (
                      <div className="purchase-delivery">
                        <div className="purchase-section-label">
                          <Truck size={15} />
                          <span>{FULFILLMENT_STATES[order.fulfillment_status] || 'Chờ xử lý'}</span>
                        </div>
                        <DeliveryProgress status={order.fulfillment_status} />
                        {order.tracking_number && (
                          <p className="purchase-tracking">
                            {order.courier} <span>·</span> Mã vận đơn <b>{order.tracking_number}</b>
                          </p>
                        )}
                      </div>
                    ) : (
                      <p className="purchase-state-note">
                        <Clock3 size={15} />
                        {order.cancellation_reason === 'EXPIRED'
                          ? 'Đơn đã hết thời gian giữ hàng.'
                          : order.status === 'PENDING_PAYMENT'
                            ? 'Hoàn tất thanh toán để Mộc chuẩn bị món đồ của bạn.'
                            : state[0]}
                      </p>
                    )}
                  </div>
                  <aside className="purchase-address">
                    <h3>
                      <MapPin size={15} />
                      Thông tin nhận hàng
                    </h3>
                    {order.shipping ? (
                      <>
                        <p className="purchase-recipient">{order.shipping.full_name}</p>
                        <p className="purchase-phone">{order.shipping.phone}</p>
                        <p className="purchase-street">
                          {order.shipping.address}
                          <br />
                          {order.shipping.city}
                        </p>
                      </>
                    ) : (
                      <p className="purchase-address-empty">Đơn này chưa có thông tin nhận hàng.</p>
                    )}
                  </aside>
                </div>
                <OrderFollowup
                  order={order}
                  claim={claims.find((claim) => claim.order_id === order.id)}
                  onChanged={() => fetchOrders()}
                />
                <footer className="purchase-footer">
                  <div className="purchase-total">
                    {Number(order.discount_amount || 0) > 0 && (
                      <p>
                        Mã {order.coupon_code} <span>−{money(order.discount_amount)}</span>
                      </p>
                    )}
                    {Number(order.shipping_fee || 0) > 0 && (
                      <p>
                        Phí vận chuyển <span>{money(order.shipping_fee)}</span>
                      </p>
                    )}
                    <div>
                      <span>Tổng thanh toán</span>
                      <strong>{money(order.total_amount)}</strong>
                    </div>
                  </div>
                  <div className="order-actions purchase-actions">
                    {canCancel && (
                      <Button
                        variant="ghost"
                        busy={busy === order.id}
                        onClick={() => cancel(order)}
                      >
                        {order.status === 'CANCEL_PENDING' ? 'Thử xác nhận hủy' : 'Hủy đơn'}
                      </Button>
                    )}
                    {order.status === 'CHECKOUT_PENDING' && (
                      <Button busy={busy === order.id} onClick={() => resume(order)}>
                        Thử xác nhận lại <RefreshCw size={15} />
                      </Button>
                    )}
                    {canPay && (
                      <Button onClick={() => store.setPaymentOrder(order)}>
                        {order.status === 'PENDING_PAYMENT' ? 'Thanh toán' : 'Tiếp tục xác nhận'}
                        <ArrowRight size={15} />
                      </Button>
                    )}
                    {paid &&
                      order.fulfillment_status === 'DELIVERED' &&
                      !claims.some(
                        (claim) => claim.order_id === order.id && claim.status === 'REFUNDED',
                      ) &&
                      order.items[0] && (
                        <Link
                          className="button button-outline purchase-review"
                          to={`/san-pham/${order.items[0].product_id}`}
                        >
                          Viết đánh giá <ArrowRight size={15} />
                        </Link>
                      )}
                  </div>
                </footer>
              </article>
            );
          })}
        </div>
      )}
      {more && (
        <div className="load-more">
          <Button variant="outline" busy={loading} onClick={() => fetchOrders(true)}>
            Xem thêm đơn hàng
          </Button>
        </div>
      )}
    </main>
  );
}
