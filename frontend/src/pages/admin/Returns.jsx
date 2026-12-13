import { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react';
import { useStore } from '../../Store';
import { request, errorText } from '../../lib/api';
import { money, date, FULFILLMENT_STATES } from '../../lib/format';
import { returnLabels } from '../../lib/returns';
import { Button, Dialog } from '../../components/UI';
import { ReturnPhotos } from '../../components/Photos';

const labels = {
  approve: 'Duyệt yêu cầu',
  reject: 'Từ chối',
  received: 'Đã nhận lại hàng',
  refund: 'Ghi nhận đã hoàn tiền',
  restock: 'Lưu xử lý kho',
};
const stockLabels = {
  NOT_DECIDED: 'Chưa xử lý kho',
  PENDING: 'Chờ nhập kho',
  APPLIED: 'Đã nhập lại kho',
  SKIPPED: 'Không nhập lại kho bán',
};
function stockStatus(row) {
  return row.restock_status || (row.stock_returned ? 'APPLIED' : 'NOT_DECIDED');
}
function actions(row) {
  if (row.status === 'REQUESTED') return ['approve', 'reject'];
  if (row.status === 'APPROVED' && row.kind === 'RETURN') return ['received'];
  if (
    !['APPROVED', 'RETURN_RECEIVED', 'REFUND_PENDING', 'REFUND_FAILED', 'REFUNDED'].includes(
      row.status,
    )
  )
    return [];
  const available = row.status === 'REFUNDED' ? [] : ['refund'];
  if (['NOT_DECIDED', 'PENDING'].includes(stockStatus(row))) available.unshift('restock');
  return available;
}
export default function Returns() {
  const { session } = useStore();
  const [rows, setRows] = useState([]),
    [status, setStatus] = useState(''),
    [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false),
    [error, setError] = useState('');
  const [selected, setSelected] = useState(null),
    [note, setNote] = useState(''),
    [accepted, setAccepted] = useState(false),
    [reference, setReference] = useState(''),
    [quantities, setQuantities] = useState({}),
    [busy, setBusy] = useState(false),
    [actionError, setActionError] = useState('');
  const sequence = useRef(0),
    inFlight = useRef(false);
  async function load(start = offset, signal) {
    const version = ++sequence.current;
    setLoading(true);
    setError('');
    try {
      const data = await request(
        '/orders/admin/returns?' +
          new URLSearchParams({ offset: start, limit: 20, ...(status ? { status } : {}) }),
        { token: session.token, signal },
      );
      if (version === sequence.current) {
        setRows(data);
        setOffset(start);
        setSelected((current) =>
          current ? data.find((row) => row.id === current.id) || current : null,
        );
      }
    } catch (failure) {
      if (!signal?.aborted && version === sequence.current) setError(errorText(failure));
    } finally {
      if (!signal?.aborted && version === sequence.current) setLoading(false);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    load(0, controller.signal);
    return () => {
      sequence.current++;
      controller.abort();
    };
  }, [status, session.token]);
  function open(row) {
    setSelected(row);
    setNote('');
    setAccepted(false);
    setReference('');
    setQuantities({});
    setActionError('');
  }
  const available = selected ? actions(selected) : [];
  const selectStock =
    selected?.kind === 'RETURN' &&
    stockStatus(selected) === 'NOT_DECIDED' &&
    available.includes('restock');
  const orderItems = selected?.order?.items || [];

  async function handle(action, skipStock = false) {
    if (inFlight.current) return;
    if (note.trim().length < 5) {
      setActionError('Nhập ghi chú xử lý ít nhất 5 ký tự.');
      return;
    }
    if (action === 'refund' && !accepted) {
      setActionError('Cần xác nhận cửa hàng đã xử lý hoàn tiền.');
      return;
    }
    let restockItems = skipStock ? [] : undefined;
    if (action === 'restock' && selectStock) {
      if (
        !orderItems.length ||
        orderItems.some((item) => {
          const value = quantities[item.product_id];
          return !/^\d+$/.test(value ?? '') || Number(value) > item.quantity;
        })
      ) {
        setActionError(
          'Nhập số lượng còn bán được cho từng món. Nhập 0 nếu không đưa món đó về kho bán.',
        );
        return;
      }
      restockItems = orderItems
        .map((item) => ({
          product_id: item.product_id,
          quantity: Number(quantities[item.product_id]),
        }))
        .filter((item) => item.quantity > 0);
    }
    inFlight.current = true;
    setBusy(true);
    setActionError('');
    try {
      const result = await request(`/orders/admin/returns/${selected.id}/action`, {
        method: 'POST',
        token: session.token,
        body: {
          action,
          expected_status: selected.status,
          note: note.trim(),
          ...(action === 'refund'
            ? { confirmed: accepted, refund_reference: reference.trim() || null }
            : {}),
          ...(restockItems !== undefined ? { restock_items: restockItems } : {}),
        },
      });
      setSelected(result);
      setAccepted(false);
      setNote('');
      if (action === 'refund') setReference('');
      if (action === 'restock') setQuantities({});
      await load();
    } catch (failure) {
      setActionError(errorText(failure));
      setAccepted(false);
      await load();
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="admin-returns">
      <div className="section-heading console-page-title">
        <div>
          <p className="eyebrow">CHĂM SÓC SAU MUA HÀNG</p>
          <h1>Đổi trả & hoàn tiền</h1>
          <p className="muted">
            Duyệt yêu cầu, nhận lại hàng và ghi nhận khoản hoàn tiền do cửa hàng xử lý.
          </p>
        </div>
        <Button variant="outline" busy={loading} onClick={() => load()}>
          <RefreshCw size={15} />
          Làm mới
        </Button>
      </div>
      <label className="return-filter">
        Trạng thái
        <select value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">Tất cả</option>
          {Object.entries(returnLabels).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              <th>Đơn hàng</th>
              <th>Yêu cầu</th>
              <th>Số tiền</th>
              <th>Trạng thái</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>
                  <strong>#{row.order_id.slice(0, 8).toUpperCase()}</strong>
                  <small>{date(row.created_at)}</small>
                </td>
                <td>{row.kind === 'CANCEL' ? 'Hủy trước khi gửi' : 'Trả hàng'}</td>
                <td>{money(row.amount)}</td>
                <td>
                  {returnLabels[row.status]}
                  {stockStatus(row) !== 'NOT_DECIDED' && (
                    <small>{stockLabels[stockStatus(row)]}</small>
                  )}
                </td>
                <td>
                  <button className="text-link" onClick={() => open(row)}>
                    Xử lý
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && !loading && <p className="admin-empty">Chưa có yêu cầu phù hợp.</p>}
      </div>
      <div className="reconciliation-pagination">
        <span>Trang {Math.floor(offset / 20) + 1}</span>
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
            disabled={rows.length < 20 || loading}
            onClick={() => load(offset + 20)}
          >
            Sau
            <ChevronRight size={15} />
          </Button>
        </div>
      </div>
      {selected && (
        <Dialog
          title={'Yêu cầu đơn #' + selected.order_id.slice(0, 8).toUpperCase()}
          onClose={() => {
            if (!busy) setSelected(null);
          }}
          className="admin-dialog"
        >
          <div className="return-case-summary">
            <span>{selected.kind === 'CANCEL' ? 'Hủy và hoàn tiền' : 'Trả hàng và hoàn tiền'}</span>
            <strong>{returnLabels[selected.status]}</strong>
            <p>{selected.reason}</p>
            <ReturnPhotos claim={selected} />
            <dl>
              <dt>Tổng đề nghị hoàn</dt>
              <dd>{money(selected.amount)}</dd>
              <dt>Giao hàng</dt>
              <dd>{FULFILLMENT_STATES[selected.order.fulfillment_status]}</dd>
              <dt>Nhập lại kho</dt>
              <dd>{stockLabels[stockStatus(selected)]}</dd>
              {!!selected.restock_items?.length && (
                <>
                  <dt>Số lượng nhập lại</dt>
                  <dd>
                    {selected.restock_items.map((line) => (
                      <div key={line.product_id}>
                        {orderItems.find((item) => item.product_id === line.product_id)
                          ?.product_name || `Sản phẩm #${line.product_id}`}{' '}
                        × {line.quantity}
                      </div>
                    ))}
                  </dd>
                </>
              )}
              <dt>Thanh toán ban đầu</dt>
              <dd>
                {selected.order.payment_provider === 'mock' ? 'Mock thử nghiệm' : 'VNPAY Sandbox'}
              </dd>
              <dt>Hình thức ghi nhận hoàn</dt>
              <dd>
                {selected.refund_method === 'MANUAL'
                  ? 'Quản trị xác nhận'
                  : selected.refund_method === 'PROVIDER'
                    ? 'Cổng thanh toán (lịch sử)'
                    : 'Chưa ghi nhận'}
              </dd>
              {selected.refunded_at && (
                <>
                  <dt>Ngày ghi nhận</dt>
                  <dd>{date(selected.refunded_at)}</dd>
                </>
              )}
              {selected.refund_reference && (
                <>
                  <dt>Mã tham chiếu hoàn tiền</dt>
                  <dd>{selected.refund_reference}</dd>
                </>
              )}
            </dl>
          </div>
          {selected.status === 'REFUND_PENDING' && (
            <p className="pending-note" role="status">
              Cửa hàng cần xử lý hoàn tiền rồi ghi nhận tại đây. Trạng thái này chưa xác nhận đã
              hoàn tất.
            </p>
          )}
          {selected.status === 'REFUND_FAILED' && (
            <p className="form-error" role="alert">
              Yêu cầu cũ chưa hoàn tất. Cửa hàng có thể xử lý bên ngoài rồi ghi nhận kết quả tại
              đây.
            </p>
          )}
          {selected.status === 'REFUNDED' && (
            <p className="reconciliation-message" role="status">
              Đã lưu xác nhận hoàn tiền. Giao dịch thanh toán ban đầu vẫn được giữ trong lịch sử.
            </p>
          )}
          {available.length > 0 && (
            <div className="form-stack">
              {available.includes('refund') && (
                <p className="muted">
                  Thao tác này lưu xác nhận của quản trị; hệ thống không tự chuyển tiền. Hãy ghi rõ
                  cách hoàn tiền nếu cần.
                </p>
              )}
              {stockStatus(selected) === 'PENDING' && (
                <p className="form-error" role="alert">
                  Kho đang chờ cập nhật. Bạn có thể thử lại với số lượng đã lưu.
                </p>
              )}
              {selectStock && (
                <div className="form-stack">
                  <p className="muted">
                    Kiểm tra hàng đã nhận. Nhập số lượng còn bán được, dùng 0 cho món không nhập
                    lại.
                  </p>
                  {orderItems.map((item) => (
                    <label key={item.product_id}>
                      {item.product_name} (tối đa {item.quantity})
                      <input
                        type="number"
                        min="0"
                        max={item.quantity}
                        step="1"
                        value={quantities[item.product_id] ?? ''}
                        onChange={(event) =>
                          setQuantities({ ...quantities, [item.product_id]: event.target.value })
                        }
                      />
                    </label>
                  ))}
                </div>
              )}
              {selected.kind === 'CANCEL' &&
                stockStatus(selected) === 'NOT_DECIDED' &&
                available.includes('restock') && (
                  <p className="muted">
                    Chỉ chọn nhập kho sau khi kiểm tra hàng chưa gửi và đã sẵn sàng bán lại.
                  </p>
                )}
              <label>
                Ghi chú xử lý
                <textarea
                  aria-label="Ghi chú xử lý"
                  rows={3}
                  minLength={5}
                  maxLength={500}
                  value={note}
                  onChange={(event) => setNote(event.target.value)}
                />
              </label>
              {available.includes('refund') && (
                <>
                  <label>
                    Mã tham chiếu hoàn tiền (nếu có)
                    <input
                      maxLength={120}
                      value={reference}
                      onChange={(event) => setReference(event.target.value)}
                    />
                  </label>
                  <label className="admin-checkbox">
                    <input
                      type="checkbox"
                      checked={accepted}
                      onChange={(event) => setAccepted(event.target.checked)}
                    />
                    Tôi xác nhận cửa hàng đã xử lý hoàn toàn bộ {money(selected.amount)} cho khách.
                  </label>
                </>
              )}
              {actionError && (
                <p className="form-error" role="alert">
                  {actionError}
                </p>
              )}
              <div className="dialog-actions">
                {selected.kind === 'CANCEL' &&
                  stockStatus(selected) === 'NOT_DECIDED' &&
                  available.includes('restock') && (
                    <Button variant="outline" busy={busy} onClick={() => handle('restock', true)}>
                      Không nhập lại
                    </Button>
                  )}
                {available.map((action) => (
                  <Button
                    key={action}
                    variant={action === 'reject' ? 'outline' : 'primary'}
                    busy={busy}
                    onClick={() => handle(action)}
                  >
                    {action === 'restock' && stockStatus(selected) === 'PENDING'
                      ? 'Thử nhập kho lại'
                      : action === 'restock' && selected.kind === 'CANCEL'
                        ? 'Nhập lại hàng chưa gửi'
                        : labels[action]}
                  </Button>
                ))}
              </div>
            </div>
          )}
          {selected.admin_note && <p className="muted">Ghi chú gần nhất: {selected.admin_note}</p>}
        </Dialog>
      )}
    </section>
  );
}
