import { useEffect, useState } from 'react';
import { Pencil, Plus, Power, RefreshCw, TicketPercent } from 'lucide-react';
import { useStore } from '../../Store';
import { errorText, request } from '../../lib/api';
import { money } from '../../lib/format';
import { fromVietnamInput, vietnamInput } from '../../lib/adminDates';
import { Button, Dialog } from '../../components/UI';

const states = {
  ACTIVE: ['Đang hoạt động', 'success'],
  SCHEDULED: ['Chưa bắt đầu', 'waiting'],
  EXPIRED: ['Đã hết hạn', 'muted'],
  DISABLED: ['Tạm ngưng', 'muted'],
  EXHAUSTED: ['Hết lượt', 'failed'],
};
function timeText(value) {
  return new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(new Date(value));
}
export default function Coupons() {
  const store = useStore();
  const [page, setPage] = useState(null),
    [offset, setOffset] = useState(0),
    [version, setVersion] = useState(0);
  const [editing, setEditing] = useState(null),
    [kind, setKind] = useState('PERCENT'),
    [loading, setLoading] = useState(true),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [formError, setFormError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    request('/orders/admin/coupons?limit=25&offset=' + offset, {
      token: store.session.token,
      signal: controller.signal,
    })
      .then(setPage)
      .catch((error) => {
        if (!controller.signal.aborted) setError(errorText(error));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [store.session.token, offset, version]);
  function edit(coupon = {}) {
    setEditing(coupon);
    setKind(coupon.kind || 'PERCENT');
    setFormError('');
  }
  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setFormError('');
    const form = new FormData(event.currentTarget);
    const optional = (name) => (form.get(name) ? String(form.get(name)) : null);
    const payload = {
      coupon_code: String(form.get('coupon_code')).trim().toUpperCase(),
      kind,
      value: String(form.get('value')),
      min_subtotal: String(form.get('min_subtotal') || '0'),
      max_discount: kind === 'PERCENT' ? optional('max_discount') : null,
      usage_limit: form.get('usage_limit') ? Number(form.get('usage_limit')) : null,
      per_customer_limit: Number(form.get('per_customer_limit')),
      starts_at: fromVietnamInput(String(form.get('starts_at'))),
      ends_at: fromVietnamInput(String(form.get('ends_at'))),
      is_active: form.get('is_active') === 'on',
    };
    try {
      await request(editing.id ? '/orders/admin/coupons/' + editing.id : '/orders/admin/coupons', {
        method: editing.id ? 'PUT' : 'POST',
        token: store.session.token,
        body: payload,
      });
      setEditing(null);
      setVersion((value) => value + 1);
      store.notify('Đã lưu mã giảm giá.');
    } catch (error) {
      setFormError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  async function toggle(coupon) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await request('/orders/admin/coupons/' + coupon.id + '/status', {
        method: 'PATCH',
        token: store.session.token,
        body: { is_active: !coupon.is_active },
      });
      setVersion((value) => value + 1);
      store.notify(coupon.is_active ? 'Đã tạm ngưng mã.' : 'Đã bật lại mã.');
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <div className="section-heading console-page-title">
        <div>
          <p className="eyebrow">ƯU ĐÃI ĐÚNG LÚC</p>
          <h1>Mã giảm giá</h1>
          <p className="muted">Quản lý ưu đãi theo điều kiện và số lượt sử dụng.</p>
        </div>
        <Button onClick={() => edit()}>
          <Plus size={17} />
          Tạo mã giảm giá
        </Button>
      </div>
      <div className="console-info">
        <TicketPercent size={19} />
        <p>
          Mỗi đơn áp dụng một mã. Lượt đang giữ được tính vào giới hạn; lượt được trả lại khi xác
          nhận hủy hoặc thanh toán thất bại.
        </p>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="panel-heading coupons-count">
        <span>{page?.total ?? '—'} mã giảm giá</span>
        <button
          className="subtle-link"
          disabled={loading}
          onClick={() => setVersion((value) => value + 1)}
        >
          <RefreshCw size={14} />
          Làm mới
        </button>
      </div>
      <div className="admin-table-wrap coupon-table">
        <table className="admin-table">
          <thead>
            <tr>
              <th>Mã & ưu đãi</th>
              <th>Điều kiện</th>
              <th>Thời gian (VN)</th>
              <th>Đã dùng / Đang giữ</th>
              <th>Trạng thái</th>
              <th>
                <span className="sr-only">Thao tác</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {page?.items.map((coupon) => (
              <tr key={coupon.id}>
                <td>
                  <b className="coupon-code">{coupon.coupon_code}</b>
                  <small>
                    Giảm{' '}
                    {coupon.kind === 'PERCENT'
                      ? String(Number(coupon.value)) + '%'
                      : money(coupon.value)}
                    {coupon.max_discount ? ' · tối đa ' + money(coupon.max_discount) : ''}
                  </small>
                </td>
                <td>
                  Từ {money(coupon.min_subtotal)}
                  <small>{coupon.per_customer_limit} lượt / khách</small>
                  <small>
                    Còn{' '}
                    {coupon.remaining_uses === null
                      ? 'không giới hạn'
                      : coupon.remaining_uses + ' lượt'}
                  </small>
                </td>
                <td>
                  {timeText(coupon.starts_at)}
                  <small>đến {timeText(coupon.ends_at)}</small>
                </td>
                <td>
                  <b>{coupon.consumed_uses}</b> / {coupon.reserved_uses}
                  <small>Tổng giới hạn: {coupon.usage_limit ?? 'không giới hạn'}</small>
                </td>
                <td>
                  <span className={'status-tag status-' + states[coupon.state][1]}>
                    {states[coupon.state][0]}
                  </span>
                </td>
                <td>
                  <div className="table-actions">
                    <button
                      className="icon-button"
                      aria-label={'Chỉnh sửa mã ' + coupon.coupon_code}
                      onClick={() => edit(coupon)}
                    >
                      <Pencil size={16} />
                    </button>
                    <button
                      className="icon-button"
                      disabled={busy}
                      aria-label={
                        (coupon.is_active ? 'Tạm ngưng mã ' : 'Bật mã ') + coupon.coupon_code
                      }
                      onClick={() => toggle(coupon)}
                    >
                      <Power size={16} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!loading && !page?.items.length && (
          <div className="console-empty">
            <TicketPercent size={30} />
            <h2>Ưu đãi đầu tiên của cửa hàng</h2>
            <p>Tạo mã với giá trị đơn tối thiểu, thời hạn và giới hạn lượt phù hợp.</p>
          </div>
        )}
        {loading && <p className="console-loading">Đang tải mã giảm giá…</p>}
      </div>
      {page && page.total > 25 && (
        <div className="console-pagination">
          <Button
            variant="outline"
            disabled={offset === 0 || loading}
            onClick={() => setOffset(Math.max(0, offset - 25))}
          >
            Trang trước
          </Button>
          <span>
            {offset + 1}–{Math.min(offset + 25, page.total)} / {page.total}
          </span>
          <Button
            variant="outline"
            disabled={offset + 25 >= page.total || loading}
            onClick={() => setOffset(offset + 25)}
          >
            Trang sau
          </Button>
        </div>
      )}
      {editing && (
        <Dialog
          title={editing.id ? 'Chỉnh sửa ưu đãi' : 'Một ưu đãi mới'}
          onClose={() => setEditing(null)}
          className="coupon-dialog"
        >
          <form className="form-stack" onSubmit={submit}>
            <label>
              Mã giảm giá
              <input
                name="coupon_code"
                className="code-input"
                required
                minLength={3}
                maxLength={32}
                pattern="[A-Za-z0-9][A-Za-z0-9_-]*"
                readOnly={Boolean(editing.id)}
                defaultValue={editing.coupon_code || ''}
                placeholder="Ví dụ: MOC10"
              />
            </label>
            <div className="form-columns">
              <label>
                Loại giảm
                <select
                  disabled={Boolean(editing.id)}
                  value={kind}
                  onChange={(event) => setKind(event.target.value)}
                >
                  <option value="PERCENT">Theo phần trăm</option>
                  <option value="FIXED">Số tiền cố định</option>
                </select>
              </label>
              <label>
                {kind === 'PERCENT' ? 'Giá trị giảm (%)' : 'Giá trị giảm (VND)'}
                <input
                  name="value"
                  type="number"
                  min="0.01"
                  max={kind === 'PERCENT' ? '99.99' : '9999999999.99'}
                  step="0.01"
                  required
                  defaultValue={editing.value}
                />
              </label>
            </div>
            <div className="form-columns">
              <label>
                Đơn tối thiểu (VND)
                <input
                  name="min_subtotal"
                  type="number"
                  min="0"
                  step="0.01"
                  required
                  defaultValue={editing.min_subtotal ?? '0'}
                />
              </label>
              {kind === 'PERCENT' && (
                <label>
                  Giảm tối đa (VND)
                  <input
                    name="max_discount"
                    type="number"
                    min="0.01"
                    step="0.01"
                    defaultValue={editing.max_discount || ''}
                    placeholder="Không giới hạn"
                  />
                </label>
              )}
            </div>
            <div className="form-columns">
              <label>
                Tổng lượt sử dụng
                <input
                  name="usage_limit"
                  type="number"
                  min="1"
                  max="2147483647"
                  step="1"
                  defaultValue={editing.usage_limit ?? ''}
                  placeholder="Không giới hạn"
                />
              </label>
              <label>
                Lượt trên mỗi khách
                <input
                  name="per_customer_limit"
                  type="number"
                  min="1"
                  max="2147483647"
                  step="1"
                  required
                  defaultValue={editing.per_customer_limit ?? 1}
                />
              </label>
            </div>
            <div className="form-columns">
              <label>
                Bắt đầu (giờ Việt Nam)
                <input
                  name="starts_at"
                  type="datetime-local"
                  required
                  defaultValue={vietnamInput(editing.starts_at)}
                />
              </label>
              <label>
                Kết thúc (giờ Việt Nam)
                <input
                  name="ends_at"
                  type="datetime-local"
                  required
                  defaultValue={vietnamInput(
                    editing.ends_at || new Date(Date.now() + 30 * 86400000).toISOString(),
                  )}
                />
              </label>
            </div>
            <label className="checkbox-label">
              <input name="is_active" type="checkbox" defaultChecked={editing.is_active ?? true} />
              Cho phép sử dụng trong thời gian hiệu lực
            </label>
            <p className="form-footnote">
              Đơn phải còn số tiền thanh toán lớn hơn 0. Thay đổi điều kiện chỉ áp dụng cho lần đặt
              mới; đơn đã tạo giữ mức giảm đã xác nhận.
            </p>
            {formError && (
              <p className="form-error" role="alert">
                {formError}
              </p>
            )}
            <Button type="submit" busy={busy} className="full-width">
              Lưu mã giảm giá
            </Button>
          </form>
        </Dialog>
      )}
    </section>
  );
}
