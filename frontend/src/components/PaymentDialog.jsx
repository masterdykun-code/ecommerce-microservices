import { useEffect, useState } from 'react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { Dialog } from './UI';
import DemoPaymentDialog from './DemoPaymentDialog';
import { VnpayPaymentDialog } from './VnpayPayment';
import '../payment.css';

export default function PaymentDialog() {
  const store = useStore();
  const [config, setConfig] = useState(null),
    [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    request('/payments/config')
      .then((value) => {
        if (active) setConfig(value);
      })
      .catch((failure) => {
        if (active) setError(errorText(failure));
      });
    return () => {
      active = false;
    };
  }, []);
  if (config?.provider === 'mock') return <DemoPaymentDialog />;
  if (config?.provider === 'vnpay_sandbox')
    return <VnpayPaymentDialog configured={config.configured} />;
  return (
    <Dialog title="Thanh toán đơn hàng" onClose={() => store.setPaymentOrder(null)}>
      <p className={error ? 'form-error' : 'muted'} role={error ? 'alert' : 'status'}>
        {error ||
          (config
            ? 'Phương thức thanh toán chưa được hỗ trợ.'
            : 'Đang tải phương thức thanh toán…')}
      </p>
    </Dialog>
  );
}
