import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  RefreshCw,
  Search,
} from 'lucide-react';
import { useStore } from '../../Store';
import { request, errorText } from '../../lib/api';
import { date, money, ORDER_STATES } from '../../lib/format';
import { comparePayment, paymentDateRange, reconciliationTime } from '../../lib/reconciliation';
import { Button, Dialog } from '../../components/UI';
import NotificationLog from '../../components/NotificationLog';

const paymentLabels = { PENDING: 'Chờ xác nhận', SUCCEEDED: 'Thành công', FAILED: 'Thất bại' };
const initialFilters = { status: '', search: '', attention: false, start: '', end: '' };
function Badge({ state }) {
  return (
    <span className={`reconciliation-badge badge-${state?.toLowerCase()}`}>
      {paymentLabels[state] || state}
    </span>
  );
}

export default function Payments() {
  const { session } = useStore();
  const [data, setData] = useState(null),
    [draft, setDraft] = useState(initialFilters),
    [filters, setFilters] = useState(initialFilters);
  const [offset, setOffset] = useState(0),
    [loading, setLoading] = useState(false),
    [error, setError] = useState('');
  const [selected, setSelected] = useState(null),
    [payment, setPayment] = useState(null),
    [detail, setDetail] = useState(null),
    [detailError, setDetailError] = useState(''),
    [detailLoading, setDetailLoading] = useState(false);
  const sequence = useRef(0),
    detailSequence = useRef(0);
  async function load(start = offset) {
    const version = ++sequence.current;
    setLoading(true);
    setError('');
    try {
      const query = new URLSearchParams({
        offset: start,
        limit: 20,
        ...paymentDateRange(filters.start, filters.end),
      });
      if (filters.status) query.set('status', filters.status);
      if (filters.search.trim()) query.set('search', filters.search.trim());
      if (filters.attention) query.set('attention', 'true');
      const result = await request('/payments/admin/sessions?' + query, { token: session.token });
      if (version === sequence.current) {
        setData(result);
        setOffset(start);
      }
    } catch (failure) {
      if (version === sequence.current) setError(errorText(failure));
    } finally {
      if (version === sequence.current) setLoading(false);
    }
  }
  useEffect(() => {
    load(0);
    return () => {
      sequence.current++;
      detailSequence.current++;
    };
  }, [filters, session.token]);
  async function inspect(row, reset = true) {
    const version = ++detailSequence.current;
    if (reset) {
      setSelected(row);
      setPayment(row);
      setDetail(null);
    }
    setDetailLoading(true);
    setDetailError('');
    const results = await Promise.allSettled([
      request('/payments/admin/sessions/' + row.id, { token: session.token }),
      request(`/orders/admin/${row.order_id}/reconciliation`, { token: session.token }),
    ]);
    if (version !== detailSequence.current) return;
    if (results[0].status === 'fulfilled') {
      setPayment(results[0].value);
    }
    if (results[1].status === 'fulfilled') setDetail(results[1].value);
    const failed = results.find((result) => result.status === 'rejected');
    if (failed) setDetailError(errorText(failed.reason));
    setDetailLoading(false);
  }
  function close() {
    detailSequence.current++;
    setSelected(null);
    setDetail(null);
  }
  const compared = comparePayment(detail?.order, payment);
  return (
    <section className="reconciliation-page">
      <div className="section-heading console-page-title">
        <div>
          <p className="eyebrow">QUẢN LÝ GIAO DỊCH</p>
          <h1>Thanh toán</h1>
          <p className="muted">Theo dõi trạng thái thanh toán VNPAY và thông tin đơn hàng.</p>
        </div>
        <Button variant="outline" busy={loading} onClick={() => load()}>
          <RefreshCw size={15} />
          Làm mới
        </Button>
      </div>
      <div className="reconciliation-summary" aria-label="Tổng quan toàn bộ phiên thanh toán">
        {[
          ['PENDING', 'Chờ xác nhận'],
          ['SUCCEEDED', 'Thành công'],
          ['FAILED', 'Thất bại'],
          ['attention', 'Cần kiểm tra'],
        ].map(([key, label]) => (
          <div key={key}>
            <span>{label}</span>
            <strong>{data?.summary[key] ?? '—'}</strong>
            <small>Toàn bộ phiên</small>
          </div>
        ))}
      </div>
      <form
        className="reconciliation-filters"
        onSubmit={(event) => {
          event.preventDefault();
          try {
            paymentDateRange(draft.start, draft.end);
            setFilters({ ...draft });
          } catch (failure) {
            setError(failure.message);
          }
        }}
      >
        <label className="reconciliation-search">
          Tìm giao dịch
          <input
            aria-label="Tìm giao dịch"
            placeholder="Mã đơn, mã phiên hoặc mã VNPAY"
            value={draft.search}
            maxLength={120}
            onChange={(event) => setDraft({ ...draft, search: event.target.value })}
          />
        </label>
        <label>
          Kết quả
          <select
            aria-label="Kết quả thanh toán"
            value={draft.status}
            onChange={(event) => setDraft({ ...draft, status: event.target.value })}
          >
            <option value="">Tất cả</option>
            {Object.entries(paymentLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Từ ngày
          <input
            aria-label="Thanh toán từ ngày"
            type="date"
            value={draft.start}
            onChange={(event) => setDraft({ ...draft, start: event.target.value })}
          />
        </label>
        <label>
          Đến ngày
          <input
            aria-label="Thanh toán đến ngày"
            type="date"
            value={draft.end}
            onChange={(event) => setDraft({ ...draft, end: event.target.value })}
          />
        </label>
        <label className="reconciliation-attention">
          <input
            type="checkbox"
            checked={draft.attention}
            onChange={(event) => setDraft({ ...draft, attention: event.target.checked })}
          />
          Cần kiểm tra
        </label>
        <Button type="submit" busy={loading}>
          <Search size={15} />
          Lọc
        </Button>
      </form>
      <p className="reconciliation-filter-note">
        Ngày theo giờ Việt Nam · Môi trường VNPAY Sandbox
      </p>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="admin-table-wrap">
        <table className="admin-table reconciliation-table">
          <thead>
            <tr>
              <th>Đơn hàng / phiên</th>
              <th>Kết quả</th>
              <th>Số tiền</th>
              <th>Mã VNPAY</th>
              <th>Thời gian</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {data?.items.map((row) => (
              <tr key={row.id}>
                <td>
                  <strong>#{row.order_id.slice(0, 8).toUpperCase()}</strong>
                  <small title={row.id}>Phiên {row.id.slice(0, 8).toUpperCase()}</small>
                </td>
                <td>
                  <Badge state={row.status} />
                  {row.needs_attention && (
                    <small className="reconciliation-warning">
                      <AlertCircle size={12} />
                      Cần kiểm tra
                    </small>
                  )}
                </td>
                <td>{money(row.amount)}</td>
                <td>{row.provider_transaction_id || '—'}</td>
                <td>{date(row.created_at)}</td>
                <td>
                  <button
                    className="text-link"
                    onClick={() => inspect(row)}
                    aria-label={'Chi tiết giao dịch ' + row.order_id.slice(0, 8).toUpperCase()}
                  >
                    Chi tiết
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!data?.items.length && !loading && (
          <p className="admin-empty">
            {error ? 'Chưa tải được danh sách giao dịch.' : 'Chưa có giao dịch phù hợp.'}
          </p>
        )}
      </div>
      <div className="reconciliation-pagination">
        <span>
          {data
            ? `${data.total ? offset + 1 : 0}–${Math.min(offset + 20, data.total)} / ${data.total} giao dịch`
            : 'Đang tải dữ liệu…'}
        </span>
        <div>
          <Button
            variant="outline"
            disabled={!offset || loading}
            onClick={() => load(Math.max(0, offset - 20))}
          >
            <ChevronLeft size={15} />
            Trước
          </Button>
          <Button
            variant="outline"
            disabled={!data || offset + 20 >= data.total || loading}
            onClick={() => load(offset + 20)}
          >
            Sau
            <ChevronRight size={15} />
          </Button>
        </div>
      </div>
      {selected && (
        <Dialog
          title={'Chi tiết giao dịch #' + selected.order_id.slice(0, 8).toUpperCase()}
          onClose={close}
          className="reconciliation-dialog"
        >
          <div className="reconciliation-detail-heading">
            <span>
              <CreditCard size={17} />
              VNPAY Sandbox
            </span>
            <Button variant="outline" busy={detailLoading} onClick={() => inspect(selected, false)}>
              <RefreshCw size={14} />
              Tải trạng thái
            </Button>
          </div>
          {detailError && (
            <p className="form-error" role="alert">
              {detailError}
            </p>
          )}
          <div className="reconciliation-columns">
            <div>
              <h3>Cổng thanh toán</h3>
              <Badge state={payment?.status} />
              <dl>
                <dt>Số tiền</dt>
                <dd>{money(payment?.amount || '0')}</dd>
                <dt>Mã VNPAY</dt>
                <dd>{payment?.provider_transaction_id || 'Chưa có'}</dd>
                <dt>Mã phản hồi</dt>
                <dd>{payment?.response_code || '—'}</dd>
                <dt>Tạo phiên</dt>
                <dd>{payment?.created_at ? reconciliationTime(payment.created_at) : '—'}</dd>
                <dt>Xác nhận</dt>
                <dd>
                  {payment?.confirmed_at
                    ? reconciliationTime(payment.confirmed_at)
                    : 'Chưa xác nhận'}
                </dd>
              </dl>
            </div>
            <div>
              <h3>Đơn hàng</h3>
              {detail ? (
                <>
                  <span className="reconciliation-order-state">
                    {ORDER_STATES[detail.order.status]?.[0] || detail.order.status}
                  </span>
                  <dl>
                    <dt>Tổng đơn hàng</dt>
                    <dd>{money(detail.order.total_amount)}</dd>
                    <dt>Kết quả đã ghi nhận</dt>
                    <dd>{paymentLabels[detail.order.payment_status] || 'Chưa có'}</dd>
                    <dt>Giỏ sau thanh toán</dt>
                    <dd>
                      {detail.order.cart_cleanup_status === 'APPLIED'
                        ? 'Đã cập nhật'
                        : detail.order.cart_cleanup_status === 'NOT_REQUIRED'
                          ? 'Giữ nguyên'
                          : 'Chờ xử lý'}
                    </dd>
                  </dl>
                </>
              ) : (
                <p className="muted">
                  {detailLoading ? 'Đang tải đơn hàng…' : 'Chưa đọc được đơn hàng.'}
                </p>
              )}
            </div>
          </div>
          {compared.kind === 'mismatch' && (
            <p className="reconciliation-comparison comparison-mismatch" role="alert">
              {compared.message}
            </p>
          )}
          {detail && (
            <NotificationLog orderId={selected.order_id} initialRows={detail.notifications} />
          )}
        </Dialog>
      )}
    </section>
  );
}
