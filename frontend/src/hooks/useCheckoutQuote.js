import { useEffect, useState } from 'react';
import { request, errorText } from '../lib/api';

export default function useCheckoutQuote({ cart, token, couponCode, enabled }) {
  const [quote, setQuote] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [version, setVersion] = useState(0);
  const signature = cart
    .map((row) => [row.product_id, row.quantity, row.product?.price, row.generation].join(':'))
    .join('|');
  useEffect(() => {
    if (!enabled) {
      setBusy(false);
      return;
    }
    const controller = new AbortController();
    setBusy(true);
    setError('');
    setQuote(null);
    request('/orders/quote', {
      method: 'POST',
      token,
      signal: controller.signal,
      body: { coupon_code: couponCode || null },
    })
      .then((result) => {
        if (!controller.signal.aborted) setQuote(result);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorText(failure));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, [signature, token, couponCode, enabled, version]);
  return { quote, busy, error, reload: () => setVersion((value) => value + 1) };
}
