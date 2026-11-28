import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { paymentReference } from '../lib/payments';
import { Button, EmptyState } from '../components/UI';
import VnpayPayment from '../components/VnpayPayment';
import '../payment.css';

export default function PaymentReturn() {
  const store = useStore(),
    location = useLocation(),
    navigate = useNavigate();
  const ref = paymentReference(location.search),
    token = store.session?.token;
  const [order, setOrder] = useState(null),
    [error, setError] = useState(''),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    if (ref && new URLSearchParams(location.search).has('vnp_TxnRef'))
      navigate(`/thanh-toan/ket-qua?ref=${ref}`, { replace: true });
  }, [ref, location.search, navigate]);
  useEffect(() => {
    setOrder(null);
    setError('');
    if (!ref || !token) return;
    let active = true;
    (async () => {
      try {
        // Browser query flags never establish success; fetch the owner's saved session.
        const session = await request(`/payments/vnpay/sessions/${ref}`, { token });
        const result = await request(`/orders/${session.order_id}/payment-sync`, {
          method: 'POST',
          token,
          body: {},
        });
        if (active) {
          setOrder(result);
          store.refreshOrders();
          if (result.status === 'PAID') store.refreshCart().catch(store.report);
        }
      } catch (failure) {
        if (active) setError(errorText(failure));
      }
    })();
    return () => {
      active = false;
    };
  }, [ref, token, retry]);
  return (
    <main className="shell payment-return-page">
      <Link className="back-link" to="/don-hang">
        <ArrowLeft size={15} />
        Đơn hàng của tôi
      </Link>
      <div className="payment-return-card">
        <p className="eyebrow">THANH TOÁN VNPAY · SANDBOX</p>
        <h1>Kết quả thanh toán</h1>
        {!ref ? (
          <EmptyState title="Chưa tìm thấy giao dịch.">
            Bạn có thể mở đơn hàng để kiểm tra trạng thái thanh toán.
          </EmptyState>
        ) : store.restoring ? (
          <p role="status">Đang khôi phục phiên đăng nhập…</p>
        ) : !token ? (
          <EmptyState
            title="Đăng nhập để xem giao dịch."
            action={<Button onClick={store.openAuth}>Đăng nhập</Button>}
          >
            Kết quả thanh toán chỉ hiển thị cho chủ đơn hàng.
          </EmptyState>
        ) : error ? (
          <>
            <p className="form-error" role="alert">
              {error}
            </p>
            <Button variant="outline" onClick={() => setRetry((value) => value + 1)}>
              Kiểm tra lại
            </Button>
          </>
        ) : order ? (
          <VnpayPayment key={order.id} initialOrder={order} />
        ) : (
          <p role="status">Đang kiểm tra kết quả tại máy chủ…</p>
        )}
      </div>
    </main>
  );
}
