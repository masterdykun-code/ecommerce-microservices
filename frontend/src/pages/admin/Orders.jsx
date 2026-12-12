import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowRight,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  MapPin,
  Package,
  RefreshCw,
  Search,
  Truck,
  X,
} from 'lucide-react';
import { useStore } from '../../Store';
import { errorText, request } from '../../lib/api';
import { date, lineMoney, money, ORDER_STATES, FULFILLMENT_STATES } from '../../lib/format';
import { Button, Dialog } from '../../components/UI';
import NotificationLog from '../../components/NotificationLog';

const nextState = { UNFULFILLED: 'PACKING', PACKING: 'SHIPPED', SHIPPED: 'DELIVERED' };
const emptyFilters = { status: '', fulfillment: '', search: '' };
function PaymentBadge({ order }) {
  const state = ORDER_STATES[order.status] || [order.status, 'muted'];
  return (
    <span className={`status-tag status-${state[1]}`}>
      <i />
      {state[0]}
    </span>
  );
}
function DeliveryBadge({ order }) {
  return (
    <span className={`delivery-badge delivery-${order.fulfillment_status?.toLowerCase()}`}>
      <Truck size={12} />
      {FULFILLMENT_STATES[order.fulfillment_status] || 'Chờ xử lý'}
    </span>
  );
}
export default function AdminOrders() {
  const { session, report } = useStore();
  const [params, setParams] = useSearchParams();
  const customerId = params.get('customer_id');
  const [orders, setOrders] = useState([]),
    [draft, setDraft] = useState(emptyFilters),
    [filters, setFilters] = useState(emptyFilters);
  const [error, setError] = useState(''),
    [loading, setLoading] = useState(false),
    [saving, setSaving] = useState(false),
    [selected, setSelected] = useState(null),
    [history, setHistory] = useState([]),
    [historyError, setHistoryError] = useState(''),
    [historyLoading, setHistoryLoading] = useState(false),
    [offset, setOffset] = useState(0),
    [more, setMore] = useState(false);
  const sequence = useRef(0),
    detailSequence = useRef(0);
  const filtered = Boolean(customerId || filters.status || filters.fulfillment || filters.search);
  async function load(start = offset) {
    const current = ++sequence.current;
    setLoading(true);
    setError('');
    try {
      const query = new URLSearchParams({ offset: start, limit: 20 });
      if (customerId) query.set('customer_id', customerId);
      if (filters.status) query.set('status', filters.status);
      if (filters.fulfillment) query.set('fulfillment', filters.fulfillment);
      if (filters.search.trim()) query.set('search', filters.search.trim());
      const result = await request('/orders/admin/list?' + query, { token: session.token });
      if (current !== sequence.current) return;
      setOrders(result);
      setMore(result.length === 20);
      setOffset(start);
    } catch (failure) {
      if (current !== sequence.current) return;
      setError(errorText(failure));
      if (failure.status === 401) report(failure);
    } finally {
      if (current === sequence.current) setLoading(false);
    }
  }
  useEffect(() => {
    load(0);
    return () => {
      sequence.current += 1;
      detailSequence.current += 1;
    };
  }, [customerId, filters, session.token]);
  async function inspect(order) {
    const current = ++detailSequence.current;
    setSelected(order);
    setHistory([]);
    setError('');
    setHistoryError('');
    setHistoryLoading(true);
    try {
      const result = await request(`/orders/admin/${order.id}/history`, { token: session.token });
      if (current === detailSequence.current) setHistory(result);
    } catch (failure) {
      if (current === detailSequence.current) setHistoryError(errorText(failure));
    } finally {
      if (current === detailSequence.current) setHistoryLoading(false);
    }
  }
  function close() {
    detailSequence.current += 1;
    setSelected(null);
    setError('');
  }
  async function advance(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setError('');
    const body = {
      status: nextState[selected.fulfillment_status],
      expected_status: selected.fulfillment_status,
      note: String(form.get('note') || '').trim() || null,
    };
    if (body.status === 'SHIPPED') {
      body.courier = String(form.get('courier')).trim();
      body.tracking_number = String(form.get('tracking')).trim();
    }
    try {
      const updated = await request(`/orders/admin/${selected.id}/fulfillment`, {
        method: 'PATCH',
        token: session.token,
        body,
      });
      await load();
      await inspect(updated);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setSaving(false);
    }
  }
  return (
    <section className="admin-orders-page">
      <div className="section-heading console-page-title">
        <div>
          <p className="eyebrow">CHĂM CHÚT TỪNG ĐƠN HÀNG</p>
          <h1>Đơn hàng</h1>
          <p className="muted">Theo dõi thanh toán, chuẩn bị hàng và cập nhật vận chuyển.</p>
        </div>
        <Button variant="outline" busy={loading} onClick={() => load()}>
          <RefreshCw size={15} />
          Làm mới
        </Button>
      </div>
      {customerId && (
        <div className="customer-order-filter">
          <span>
            Đơn của khách <strong>#{customerId.slice(0, 8).toUpperCase()}</strong>
          </span>
          <Link className="text-link" to="/quan-ly?tab=customers">
            Về danh sách khách hàng
          </Link>
        </div>
      )}
      <form
        className="admin-orders-filters"
        onSubmit={(event) => {
          event.preventDefault();
          setFilters({ ...draft });
        }}
      >
        <label className="admin-order-search">
          Tìm đơn
          <div className="admin-order-input">
            <Search size={16} />
            <input
              aria-label="Tìm đơn"
              placeholder="Mã đơn, tên hoặc số điện thoại"
              value={draft.search}
              onChange={(event) =>
                setDraft((previous) => ({ ...previous, search: event.target.value }))
              }
              maxLength={120}
            />
          </div>
        </label>
        <label>
          Thanh toán
          <div className="admin-order-select">
            <select
              value={draft.status}
              onChange={(event) =>
                setDraft((previous) => ({ ...previous, status: event.target.value }))
              }
            >
              <option value="">Tất cả trạng thái</option>
              {Object.entries(ORDER_STATES).map(([key, value]) => (
                <option key={key} value={key}>
                  {value[0]}
                </option>
              ))}
            </select>
            <ChevronDown size={14} />
          </div>
        </label>
        <label>
          Giao hàng
          <div className="admin-order-select">
            <select
              value={draft.fulfillment}
              onChange={(event) =>
                setDraft((previous) => ({ ...previous, fulfillment: event.target.value }))
              }
            >
              <option value="">Tất cả trạng thái</option>
              {Object.entries(FULFILLMENT_STATES).map(([key, value]) => (
                <option key={key} value={key}>
                  {value}
                </option>
              ))}
            </select>
            <ChevronDown size={14} />
          </div>
        </label>
        <Button type="submit" busy={loading}>
          <Search size={15} />
          Tìm
        </Button>
      </form>
      <div className="admin-orders-list-heading">
        <h2>Danh sách đơn hàng</h2>
        <div>
          {filtered && (
            <button
              type="button"
              onClick={() => {
                setDraft(emptyFilters);
                setFilters({ ...emptyFilters });
                if (customerId) setParams({ tab: 'orders' });
              }}
            >
              <X size={13} />
              Xóa bộ lọc
            </button>
          )}
          <span>20 đơn / trang</span>
        </div>
      </div>
      {error && !selected && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="admin-table-wrap admin-orders-table" aria-busy={loading}>
        <table className="admin-table">
          <thead>
            <tr>
              <th>Đơn hàng</th>
              <th>Người nhận</th>
              <th>Thanh toán</th>
              <th>Giao hàng</th>
              <th className="admin-order-amount">Tổng tiền</th>
              <th>
                <span className="sr-only">Thao tác</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {orders.map((order) => (
              <tr key={order.id}>
                <td>
                  <b className="admin-order-number">#{order.id.slice(0, 8).toUpperCase()}</b>
                  <small>{date(order.created_at)}</small>
                </td>
                <td>
                  <span className="admin-order-customer">
                    {order.shipping?.full_name || 'Chưa có thông tin'}
                  </span>
                  <small>{order.shipping?.phone || 'Đơn hàng cũ'}</small>
                </td>
                <td>
                  <PaymentBadge order={order} />
                </td>
                <td>
                  <DeliveryBadge order={order} />
                </td>
                <td className="admin-order-amount">{money(order.total_amount)}</td>
                <td>
                  <button className="admin-order-detail-button" onClick={() => inspect(order)}>
                    Chi tiết
                    <ChevronRight size={14} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!orders.length && !loading && !error && (
          <div className="console-empty">
            <Package size={25} />
            <h2>Chưa có đơn phù hợp</h2>
            <p>Thử thay đổi mã đơn hoặc các bộ lọc phía trên.</p>
          </div>
        )}
        {loading && !orders.length && (
          <p className="console-loading">Đang tải danh sách đơn hàng…</p>
        )}
      </div>
      <div className="admin-orders-pagination">
        <span>
          {orders.length
            ? `Đang hiển thị ${offset + 1}–${offset + orders.length}`
            : 'Chưa có đơn hàng'}
        </span>
        <div>
          <Button
            variant="outline"
            disabled={offset === 0 || loading}
            onClick={() => load(Math.max(0, offset - 20))}
          >
            <ChevronLeft size={14} />
            Trang trước
          </Button>
          <Button variant="outline" disabled={!more || loading} onClick={() => load(offset + 20)}>
            Trang sau
            <ChevronRight size={14} />
          </Button>
        </div>
      </div>
      {selected && (
        <Dialog
          title={'Đơn #' + selected.id.slice(0, 8).toUpperCase()}
          onClose={close}
          className="admin-dialog admin-order-dialog"
        >
          <div className="admin-order-dialog-status">
            <PaymentBadge order={selected} />
            <DeliveryBadge order={selected} />
          </div>
          <div className="admin-order-detail-grid">
            <section>
              <h3>
                <MapPin size={15} />
                Người nhận
              </h3>
              {selected.shipping ? (
                <>
                  <b>{selected.shipping.full_name}</b>
                  <p>{selected.shipping.phone}</p>
                  <p>
                    {selected.shipping.address}, {selected.shipping.city}
                  </p>
                </>
              ) : (
                <p>Đơn cũ chưa có thông tin nhận hàng.</p>
              )}
            </section>
            <section>
              <h3>
                <Truck size={15} />
                Vận chuyển
              </h3>
              <b>{selected.courier || 'Chưa bàn giao vận chuyển'}</b>
              <p>
                {selected.tracking_number || 'Mã vận đơn sẽ có khi giao cho đơn vị vận chuyển.'}
              </p>
            </section>
          </div>
          <div className="admin-order-products">
            {selected.items.map((item) => (
              <div key={item.product_id}>
                <span>
                  <b>{item.product_name}</b>
                  <small>
                    {item.quantity} × {money(item.unit_price)}
                  </small>
                </span>
                <strong>{lineMoney(item.unit_price, item.quantity)}</strong>
              </div>
            ))}
          </div>
          <div className="admin-order-totals">
            <p>
              <span>Tiền hàng</span>
              <span>{money(selected.subtotal_amount)}</span>
            </p>
            {Number(selected.discount_amount) > 0 && (
              <p className="discount-line">
                <span>Giảm giá · {selected.coupon_code}</span>
                <span>−{money(selected.discount_amount)}</span>
              </p>
            )}
            <p>
              <b>Tổng thanh toán</b>
              <strong>{money(selected.total_amount)}</strong>
            </p>
          </div>
          {selected.status === 'PAID' && nextState[selected.fulfillment_status] && (
            <form
              onSubmit={advance}
              className="form-stack admin-order-update"
              key={selected.fulfillment_status}
            >
              <h3>Cập nhật giao hàng</h3>
              {selected.fulfillment_status === 'PACKING' && (
                <div className="form-columns">
                  <label>
                    Đơn vị vận chuyển
                    <input name="courier" required maxLength={100} />
                  </label>
                  <label>
                    Mã vận đơn
                    <input name="tracking" required maxLength={100} />
                  </label>
                </div>
              )}
              <label>
                Ghi chú xử lý
                <textarea
                  name="note"
                  maxLength={300}
                  rows={2}
                  placeholder="Ghi chú cho lần xử lý này (không bắt buộc)"
                />
              </label>
              <Button type="submit" busy={saving}>
                Chuyển sang: {FULFILLMENT_STATES[nextState[selected.fulfillment_status]]}
                <ArrowRight size={15} />
              </Button>
            </form>
          )}
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <h3 className="admin-order-history-title">Lịch sử xử lý</h3>
          {historyError && (
            <p className="form-error" role="alert">
              {historyError}
            </p>
          )}
          {historyLoading && <p className="muted">Đang tải lịch sử…</p>}
          <ol className="order-history">
            {history.map((event) => (
              <li key={event.id}>
                <b>
                  {FULFILLMENT_STATES[event.new_state] ||
                    ORDER_STATES[event.new_state]?.[0] ||
                    event.new_state}
                </b>
                <small>
                  {new Date(event.created_at).toLocaleString('vi-VN', {
                    timeZone: 'Asia/Ho_Chi_Minh',
                    dateStyle: 'short',
                    timeStyle: 'short',
                  })}
                  {event.actor_id ? ' · ' + event.actor_id.slice(0, 8) : ' · Hệ thống'}
                </small>
                {event.note && <p>{event.note}</p>}
              </li>
            ))}
          </ol>
          <NotificationLog orderId={selected.id} />
        </Dialog>
      )}
    </section>
  );
}
