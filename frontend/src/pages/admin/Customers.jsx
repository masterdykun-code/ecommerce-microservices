import { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, RefreshCw, Search } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useStore } from '../../Store';
import { Button, Dialog } from '../../components/UI';
import { request, errorText } from '../../lib/api';
import { date } from '../../lib/format';

const pageSize = 20;

export default function Customers() {
  const { session, notify, report } = useStore();
  const token = session.token;
  const [draft, setDraft] = useState('');
  const [filters, setFilters] = useState({ search: '', active: '' });
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [page, setPage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState(null);
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ offset, limit: pageSize, search: filters.search });
    if (filters.active !== '') query.set('active', filters.active);
    setLoading(true);
    setError('');
    request('/auth/admin/customers?' + query, { token, signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (!result.items.length && offset > 0) {
          setOffset(offset - pageSize);
          return;
        }
        setPage(result);
      })
      .catch((failure) => {
        if (controller.signal.aborted) return;
        setPage(null);
        setError(errorText(failure));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [token, filters, offset, version]);

  function openStatusDialog(customer) {
    setSelected(customer);
    setReason('');
    setFormError('');
  }

  async function saveStatus(event) {
    event.preventDefault();
    setSaving(true);
    setFormError('');
    try {
      const customer = await request(`/auth/admin/customers/${selected.id}/status`, {
        method: 'PATCH',
        token,
        body: { is_active: !selected.is_active, reason: reason.trim() },
      });
      setSelected(null);
      setVersion((value) => value + 1);
      notify(customer.is_active ? 'Đã mở khóa tài khoản.' : 'Đã khóa tài khoản.');
    } catch (failure) {
      setFormError(errorText(failure));
      if (failure.status === 401) report(failure);
    } finally {
      setSaving(false);
    }
  }

  const action = selected?.is_active ? 'Khóa tài khoản' : 'Mở khóa tài khoản';
  return (
    <section className="admin-customers-page">
      <div className="section-heading console-page-title">
        <div>
          <h1>Khách hàng</h1>
          <p className="muted">Tra cứu tài khoản và xem lịch sử mua hàng.</p>
        </div>
        <Button variant="outline" busy={loading} onClick={() => setVersion((value) => value + 1)}>
          <RefreshCw size={15} />
          Làm mới
        </Button>
      </div>
      <form
        className="admin-orders-filters customer-filters"
        onSubmit={(event) => {
          event.preventDefault();
          setFilters({ ...filters, search: draft.trim() });
          setOffset(0);
        }}
      >
        <label>
          Tìm khách hàng
          <div className="admin-order-input">
            <Search size={16} aria-hidden="true" />
            <input
              placeholder="Tên, email hoặc số điện thoại"
              value={draft}
              maxLength={320}
              onChange={(event) => setDraft(event.target.value)}
            />
          </div>
        </label>
        <label>
          Trạng thái tài khoản
          <select
            value={filters.active}
            onChange={(event) => {
              setFilters({ ...filters, active: event.target.value });
              setOffset(0);
            }}
          >
            <option value="">Tất cả</option>
            <option value="true">Đang hoạt động</option>
            <option value="false">Đã khóa</option>
          </select>
        </label>
        <Button type="submit">Tìm</Button>
      </form>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="admin-table-wrap admin-orders-table" aria-busy={loading}>
        <table className="admin-table">
          <thead>
            <tr>
              <th scope="col">Khách hàng</th>
              <th scope="col">Số điện thoại</th>
              <th scope="col">Trạng thái</th>
              <th scope="col">Ngày tạo</th>
              <th scope="col">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {!loading &&
              page?.items.map((customer) => (
                <tr key={customer.id}>
                  <td className="customer-account">
                    <b>{customer.full_name || 'Chưa nhập tên'}</b>
                    <small>{customer.email}</small>
                  </td>
                  <td>{customer.phone || '—'}</td>
                  <td>
                    <span
                      className={`status-tag status-${customer.is_active ? 'success' : 'failed'}`}
                    >
                      {customer.is_active ? 'Đang hoạt động' : 'Đã khóa'}
                    </span>
                    <small>
                      {customer.is_email_verified ? 'Email đã xác thực' : 'Email chưa xác thực'}
                    </small>
                  </td>
                  <td>{date(customer.created_at)}</td>
                  <td>
                    <div className="customer-actions">
                      <Link
                        className="text-link"
                        to={
                          '/quan-ly?' +
                          new URLSearchParams({ tab: 'orders', customer_id: customer.id })
                        }
                      >
                        Xem đơn
                      </Link>
                      <button
                        className="text-link"
                        type="button"
                        onClick={() => openStatusDialog(customer)}
                      >
                        {customer.is_active ? 'Khóa' : 'Mở khóa'}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
        {loading && (
          <p className="admin-empty" role="status">
            Đang tải danh sách…
          </p>
        )}
        {!loading && !error && !page?.items.length && (
          <p className="admin-empty">Không tìm thấy khách hàng phù hợp.</p>
        )}
      </div>
      {(offset > 0 || page?.has_more) && (
        <nav className="console-pagination" aria-label="Trang danh sách khách hàng">
          <Button
            variant="outline"
            disabled={loading || offset === 0}
            onClick={() => setOffset(offset - pageSize)}
          >
            <ChevronLeft size={15} /> Trước
          </Button>
          <span>Trang {offset / pageSize + 1}</span>
          <Button
            variant="outline"
            disabled={loading || !page?.has_more}
            onClick={() => setOffset(offset + pageSize)}
          >
            Sau <ChevronRight size={15} />
          </Button>
        </nav>
      )}
      {selected && (
        <Dialog
          title={action}
          onClose={() => {
            if (!saving) setSelected(null);
          }}
        >
          <p className="dialog-description">
            <strong>{selected.email}</strong>
            <br />
            {selected.is_active
              ? 'Khách sẽ đăng xuất trên mọi thiết bị. Bạn vẫn có thể xử lý các đơn của khách.'
              : 'Khách có thể đăng nhập lại sau khi tài khoản được mở khóa.'}
          </p>
          <form className="form-stack" onSubmit={saveStatus}>
            <label>
              Lý do thao tác
              <textarea
                required
                minLength={5}
                maxLength={300}
                rows={3}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            {formError && (
              <p className="form-error" role="alert">
                {formError}
              </p>
            )}
            <div className="dialog-actions">
              <Button
                type="button"
                variant="outline"
                disabled={saving}
                onClick={() => setSelected(null)}
              >
                Quay lại
              </Button>
              <Button type="submit" busy={saving} disabled={reason.trim().length < 5}>
                {action}
              </Button>
            </div>
          </form>
        </Dialog>
      )}
    </section>
  );
}
