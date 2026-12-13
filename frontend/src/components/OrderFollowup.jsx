import { useEffect, useRef, useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { request, errorText } from '../lib/api';
import { money } from '../lib/format';
import { Button, Dialog } from './UI';
import { PhotoPicker, ReturnPhotos, withPhotos } from './Photos';
import { useStore } from '../Store';

import { returnLabels } from '../lib/returns';

export default function OrderFollowup({ order, claim, onChanged }) {
  const store = useStore();
  const [mode, setMode] = useState(null),
    [busy, setBusy] = useState(false),
    [photos, setPhotos] = useState([]),
    [error, setError] = useState(''),
    [policy, setPolicy] = useState(null);
  const key = useRef(null);
  useEffect(() => {
    if (mode !== 'RETURN') return;
    const controller = new AbortController();
    setPolicy(null);
    request('/orders/return-policy', { signal: controller.signal })
      .then(setPolicy)
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorText(failure));
      });
    return () => controller.abort();
  }, [mode]);
  function open(next) {
    key.current = crypto.randomUUID();
    setPhotos([]);
    setError('');
    setMode(next);
  }
  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      if (mode === 'reorder') {
        const shipping = Object.fromEntries(
          ['full_name', 'phone', 'address', 'city'].map((name) => [
            name,
            String(form.get(name)).trim(),
          ]),
        );
        const result = await request(`/orders/${order.id}/reorder`, {
          method: 'POST',
          token: store.session.token,
          headers: { 'Idempotency-Key': key.current },
          body: {
            shipping,
            coupon_code:
              String(form.get('coupon_code') || '')
                .trim()
                .toUpperCase() || null,
          },
        });
        setMode(null);
        store.setPaymentOrder(result);
        store.refreshOrders();
        store.refreshProducts();
      } else {
        const { path, body } = withPhotos(
          `/orders/${order.id}/returns`,
          { kind: mode, reason: String(form.get('reason')).trim() },
          mode === 'RETURN' ? photos : [],
        );
        await request(path, {
          method: 'POST',
          token: store.session.token,
          headers: { 'Idempotency-Key': key.current },
          body,
        });
        setPhotos([]);
        setMode(null);
        store.notify('Đã gửi yêu cầu cho cửa hàng.');
        onChanged();
      }
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  const paid = order.status === 'PAID' && order.payment_status === 'SUCCEEDED';
  const canCancel = paid && ['UNFULFILLED', 'PACKING'].includes(order.fulfillment_status);
  const canReturn = paid && order.fulfillment_status === 'DELIVERED';
  return (
    <div className="order-followup">
      {claim ? (
        <div className={'return-progress return-' + claim.status.toLowerCase()}>
          <strong>{returnLabels[claim.status]}</strong>
          <p>{claim.admin_note || 'Cửa hàng sẽ cập nhật kết quả xử lý tại đây.'}</p>
          <ReturnPhotos claim={claim} />
          {claim.status === 'REFUND_PENDING' && (
            <small>Cửa hàng đang xử lý yêu cầu hoàn tiền và sẽ cập nhật kết quả tại đây.</small>
          )}
        </div>
      ) : (
        <div className="order-followup-actions">
          {canCancel && (
            <Button variant="ghost" onClick={() => open('CANCEL')}>
              Yêu cầu hủy và hoàn tiền
            </Button>
          )}
          {canReturn && (
            <Button variant="ghost" onClick={() => open('RETURN')}>
              Yêu cầu trả hàng
            </Button>
          )}
        </div>
      )}
      {order.status === 'PAYMENT_FAILED' && (
        <Button variant="outline" onClick={() => open('reorder')}>
          <RotateCcw size={15} />
          Đặt lại và thanh toán
        </Button>
      )}
      {mode && (
        <Dialog
          title={
            mode === 'reorder'
              ? 'Đặt lại đơn hàng'
              : mode === 'CANCEL'
                ? 'Yêu cầu hủy và hoàn tiền'
                : 'Yêu cầu trả hàng'
          }
          onClose={() => {
            if (!busy) {
              setPhotos([]);
              setMode(null);
            }
          }}
        >
          <form className="form-stack" onSubmit={submit}>
            {mode === 'reorder' ? (
              <>
                <p className="muted">
                  Tạo đơn mới với các sản phẩm đã chọn. Giá, ưu đãi và tồn kho được kiểm tra lại;
                  đơn cũ vẫn giữ lịch sử.
                </p>
                {['full_name', 'phone', 'address', 'city'].map((field, index) => (
                  <label key={field}>
                    {['Người nhận', 'Số điện thoại', 'Địa chỉ', 'Tỉnh / Thành phố'][index]}
                    <input
                      name={field}
                      required
                      maxLength={[120, 24, 300, 100][index]}
                      defaultValue={
                        field === 'phone'
                          ? store.session.user.phone || order.shipping?.phone
                          : order.shipping?.[field] || store.session.user[field] || ''
                      }
                    />
                  </label>
                ))}
                <label>
                  Mã giảm giá (tùy chọn)
                  <input name="coupon_code" maxLength={32} defaultValue={order.coupon_code || ''} />
                </label>
              </>
            ) : (
              <>
                <p className="muted">
                  {mode === 'RETURN'
                    ? `Gửi yêu cầu trong ${policy?.window_days ?? '…'} ngày kể từ khi giao hàng. Cửa hàng cần nhận lại và kiểm tra hàng, sau đó xử lý hoàn tiền theo thỏa thuận.`
                    : 'Cửa hàng sẽ kiểm tra tình trạng chuẩn bị hàng trước khi duyệt hủy.'}
                </p>
                <p className="return-amount">
                  Số tiền đề nghị hoàn <strong>{money(order.total_amount)}</strong>
                </p>
                <label>
                  Lý do yêu cầu
                  <textarea
                    name="reason"
                    required
                    minLength={10}
                    maxLength={500}
                    rows={4}
                    placeholder="Mô tả lý do để cửa hàng kiểm tra…"
                  />
                </label>
                {mode === 'RETURN' && (
                  <PhotoPicker photos={photos} onChange={setPhotos} evidence disabled={busy} />
                )}
              </>
            )}
            {error && (
              <p className="form-error" role="alert">
                {error}
              </p>
            )}
            <Button busy={busy} disabled={mode === 'RETURN' && !policy} type="submit">
              {mode === 'reorder' ? 'Tạo đơn và tiếp tục thanh toán' : 'Gửi yêu cầu'}
            </Button>
          </form>
        </Dialog>
      )}
    </div>
  );
}
