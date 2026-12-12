import { useEffect, useState } from 'react';
import { useStore } from '../../Store';
import { request, errorText } from '../../lib/api';
import { date } from '../../lib/format';
import { Button } from '../../components/UI';
const labels = {
  PAYMENT_RECONCILIATION: 'Đối soát thanh toán',
  NOTIFICATION_RETRY: 'Thử gửi lại email',
  PRODUCT_ARCHIVED: 'Ngừng bán sản phẩm',
  RETURN_APPROVE: 'Duyệt đổi trả',
  RETURN_REJECT: 'Từ chối đổi trả',
  RETURN_RECEIVED: 'Nhận lại hàng',
  RETURN_REFUND: 'Gửi lệnh hoàn tiền (lịch sử)',
  RETURN_MANUAL_REFUND: 'Ghi nhận hoàn tiền',
  RETURN_MANUAL_REFUND_PENDING: 'Chờ nhập kho để ghi nhận hoàn',
  RETURN_RESTOCKED: 'Nhập hàng về kho bán',
  RETURN_RESTOCK_PENDING: 'Chờ cập nhật nhập kho',
  RETURN_RESTOCK_SKIPPED: 'Không nhập lại kho bán',
  RETURN_REFRESH: 'Kiểm tra hoàn tiền (lịch sử)',
  PRODUCT_CREATED: 'Tạo sản phẩm',
  PRODUCT_UPDATED: 'Sửa sản phẩm',
  PRODUCT_DELETED: 'Xóa sản phẩm',
  COUPON_CREATED: 'Tạo mã giảm giá',
  COUPON_UPDATED: 'Sửa mã giảm giá',
  COUPON_STATUS_CHANGED: 'Đổi trạng thái mã',
  REVIEW_REPLIED: 'Phản hồi đánh giá',
  REVIEW_REPLY_DELETED: 'Xóa phản hồi',
  REVIEW_DELETED: 'Xóa đánh giá',
  CUSTOMER_LOCKED: 'Khóa tài khoản khách hàng',
  CUSTOMER_UNLOCKED: 'Mở khóa tài khoản khách hàng',
};
export default function Audit() {
  const { session } = useStore();
  const [rows, setRows] = useState([]),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true);
    setError('');
    const sources = [
      ['products', 'Sản phẩm'],
      ['orders', 'Đơn hàng'],
      ['reviews', 'Đánh giá'],
      ['auth', 'Khách hàng'],
    ];
    const results = await Promise.allSettled(
      sources.map(async ([path, source]) =>
        (await request('/' + path + '/admin/audit?limit=50', { token: session.token })).map(
          (row) => ({ ...row, source }),
        ),
      ),
    );
    setRows(
      results
        .flatMap((result) => (result.status === 'fulfilled' ? result.value : []))
        .sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
    );
    const failed = results.find((result) => result.status === 'rejected');
    if (failed) setError(errorText(failed.reason));
    setBusy(false);
  }
  useEffect(() => {
    load();
  }, []);
  return (
    <section>
      <div className="section-heading">
        <div>
          <p className="eyebrow">ĐỐI CHIẾU THAO TÁC</p>
          <h1>Nhật ký cửa hàng</h1>
          <p className="muted">
            50 thao tác gần nhất mỗi nhóm. Lịch sử giao hàng nằm trong chi tiết đơn.
          </p>
        </div>
        <Button variant="outline" busy={busy} onClick={load}>
          Làm mới
        </Button>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              <th>Thời gian</th>
              <th>Thao tác</th>
              <th>Đối tượng</th>
              <th>Người thực hiện</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.source + row.id}>
                <td>{date(row.created_at)}</td>
                <td>
                  {labels[row.action] || row.action}
                  <small>{row.source}</small>
                </td>
                <td>
                  {row.target_id}
                  <small>
                    {row.changed_fields.join(', ')}
                    {row.note && <span> · {row.note}</span>}
                  </small>
                </td>
                <td title={row.actor_id}>{row.actor_id.slice(0, 8)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && !busy && <p className="admin-empty">Chưa có thao tác được ghi nhận.</p>}
      </div>
    </section>
  );
}
