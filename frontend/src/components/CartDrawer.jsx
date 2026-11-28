import { useState } from 'react';
import { ArrowRight, TicketPercent, Trash2, X } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { cents, formatCents, lineMoney, money } from '../lib/format';
import { load, save } from '../lib/storage';
import { Button, Dialog, EmptyState, ProductImage, Quantity } from './UI';
import PhoneContact from './PhoneContact';
import useCheckoutQuote from '../hooks/useCheckoutQuote';
import { hasAccountPhone, normalizePhone } from '../lib/phone';

export default function CartDrawer() {
  const store = useStore();
  const [phoneBusy, setPhoneBusy] = useState(false);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const [code, setCode] = useState(''),
    [selectedCoupon, setSelectedCoupon] = useState(null);
  const [shipping, setShipping] = useState(() => {
    const saved = load('shipping:' + store.session?.user.id) || {},
      user = store.session?.user || {};
    return Object.fromEntries(
      ['full_name', 'phone', 'address', 'city'].map((field) => [
        field,
        user[field] || saved[field] || '',
      ]),
    );
  });
  const phoneReady = store.session?.user.phone
    ? hasAccountPhone(store.session.user, shipping.phone)
    : Boolean(normalizePhone(shipping.phone));
  const total = store.cart.reduce(
    (sum, row) => (row.product ? sum + cents(row.product.price) * BigInt(row.quantity) : sum),
    0n,
  );
  const missing = store.cart.some((row) => !row.product || row.product.is_active === false),
    count = store.cart.reduce((sum, row) => sum + row.quantity, 0);
  const pending = store.session && load('checkout:' + store.session.user.id);
  const {
    quote,
    busy: previewBusy,
    error: couponError,
    reload: reloadQuote,
  } = useCheckoutQuote({
    cart: store.cart,
    token: store.session?.token,
    couponCode: selectedCoupon,
    enabled: Boolean(store.session && store.cart.length && !pending),
  });
  const applied =
    quote?.coupon_code && quote.coupon_code === code.trim().toUpperCase() ? quote : null;
  const locked = store.cartBusy || busy || previewBusy || Boolean(pending);
  const payable = quote ? cents(quote.total_amount) : total;
  function applyCoupon(event) {
    event.preventDefault();
    if (!code.trim() || previewBusy) return;
    setSelectedCoupon(code.trim().toUpperCase());
    reloadQuote();
  }
  async function checkout() {
    if (!store.session || busy) return;
    if (!pending && !phoneReady) {
      setError('Vui lòng lưu số điện thoại hợp lệ; nếu đổi số đã lưu, hãy xác nhận qua email.');
      return;
    }
    if (!pending && !document.getElementById('checkout-shipping')?.reportValidity()) return;
    setBusy(true);
    setError('');
    const storageKey = 'checkout:' + store.session.user.id;
    let attempt;
    try {
      if (!pending && !store.session.user.phone) {
        await store.updateProfile({ phone: normalizePhone(shipping.phone) });
      }
      attempt = load(storageKey) || {
        key: crypto.randomUUID(),
        coupon_code: applied?.coupon_code || null,
        shipping,
        createdAt: Date.now(),
      };
      save(storageKey, attempt);
      save('shipping:' + store.session.user.id, attempt.shipping || shipping);
      const order = await request('/orders/checkout', {
        method: 'POST',
        token: store.session.token,
        body: { coupon_code: attempt.coupon_code || null, shipping: attempt.shipping || null },
        headers: { 'Idempotency-Key': attempt.key },
      });
      if (order.status !== 'PENDING_PAYMENT') throw new Error('Unexpected checkout state');
      save(storageKey, null);
      store.refreshOrders();
      store.refreshProducts();
      store.setCartOpen(false);
      store.setPaymentOrder(order);
    } catch (error) {
      if (error.orderId && attempt) save(storageKey, { ...attempt, orderId: error.orderId });
      if (
        error.status === 409 &&
        (!error.orderStatus ||
          error.orderStatus === 'CHECKOUT_FAILED' ||
          error.orderStatus === 'CANCELLED')
      )
        save(storageKey, null);
      if (error.status === 401) store.report(error);
      setError(errorText(error));
      store.refreshProducts();
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={'Giỏ hàng của bạn (' + count + ')'}
      onClose={() => store.setCartOpen(false)}
      className="cart-drawer"
    >
      {store.cart.length ? (
        <>
          <div className="cart-lines">
            {store.cart.map((row) => (
              <div className="cart-line" key={row.product_id}>
                <ProductImage product={row.product || { name: 'Chưa tải được sản phẩm' }} />
                <div className="cart-line-info">
                  <span className="eyebrow">
                    {row.product?.category || 'Chưa tải được sản phẩm'}
                  </span>
                  <h3>{row.product?.name || 'Sản phẩm #' + row.product_id}</h3>
                  <p>
                    {row.product
                      ? money(row.product.price)
                      : 'Bạn thử mở lại giỏ để tải thông tin nhé.'}
                  </p>
                  <Quantity
                    value={row.quantity}
                    max={Math.max(row.quantity, row.product?.stock || 0)}
                    disabled={locked || row.product?.is_active === false}
                    onChange={(quantity) => store.changeQuantity(row.product_id, quantity)}
                  />
                </div>
                <div className="cart-line-end">
                  <button
                    className="icon-button"
                    aria-label={'Xóa ' + (row.product?.name || 'sản phẩm') + ' khỏi giỏ'}
                    disabled={locked}
                    onClick={() => store.changeQuantity(row.product_id, 0)}
                  >
                    <Trash2 size={16} />
                  </button>
                  <b>{row.product ? lineMoney(row.product.price, row.quantity) : '—'}</b>
                </div>
              </div>
            ))}
          </div>
          <div className="cart-summary">
            <form className="cart-coupon" onSubmit={applyCoupon}>
              <label htmlFor="cart-coupon-code">
                <TicketPercent size={16} />
                Mã giảm giá
              </label>
              <div>
                <input
                  id="cart-coupon-code"
                  placeholder="Nhập mã ưu đãi"
                  value={code}
                  minLength={3}
                  maxLength={32}
                  disabled={locked}
                  onChange={(event) => {
                    setCode(event.target.value);
                    setSelectedCoupon(null);
                  }}
                />
                {code && !locked && (
                  <button
                    type="button"
                    className="coupon-clear"
                    aria-label="Bỏ mã giảm giá"
                    onClick={() => {
                      setCode('');
                      setSelectedCoupon(null);
                    }}
                  >
                    <X size={14} />
                  </button>
                )}
                <Button
                  variant="outline"
                  busy={previewBusy}
                  disabled={!code.trim() || locked}
                  type="submit"
                >
                  Áp dụng
                </Button>
              </div>
              {couponError && (
                <p className="form-error" role="alert">
                  {couponError}{' '}
                  <button type="button" className="text-link" onClick={reloadQuote}>
                    Tính lại
                  </button>
                </p>
              )}
              {applied && (
                <p className="coupon-applied">
                  Đã áp dụng {applied.coupon_code} · Giảm {money(applied.discount_amount)}
                </p>
              )}
            </form>
            <div className="cart-money-lines">
              <div>
                <span>Tiền hàng</span>
                <span>{quote ? money(quote.subtotal_amount) : formatCents(total)}</span>
              </div>
              {applied && (
                <div className="discount-line">
                  <span>Giảm giá · {applied.coupon_code}</span>
                  <span>−{money(applied.discount_amount)}</span>
                </div>
              )}
              <div>
                <span>Phí vận chuyển</span>
                <span>
                  {quote
                    ? cents(quote.shipping_fee) === 0n
                      ? 'Miễn phí'
                      : money(quote.shipping_fee)
                    : 'Đang tính…'}
                </span>
              </div>
              <div className="cart-payable">
                <span>Tổng thanh toán</span>
                <strong>{quote || pending ? formatCents(payable) : 'Đang tính…'}</strong>
              </div>
            </div>
            <form
              id="checkout-shipping"
              onSubmit={(event) => {
                event.preventDefault();
                checkout();
              }}
            >
              <fieldset className="shipping-fields form-stack" disabled={Boolean(pending) || busy}>
                <legend>Thông tin nhận hàng</legend>
                {[
                  ['full_name', 'Họ tên người nhận', 120, 'name'],
                  ['phone', 'Số điện thoại', 24, 'tel'],
                  ['address', 'Địa chỉ nhận hàng', 300, 'street-address'],
                  ['city', 'Tỉnh / Thành phố', 100, 'address-level1'],
                ].map(([key, label, max, auto]) => (
                  <div className="checkout-address-field" key={key}>
                    <label>
                      {label}
                      <input
                        name={key}
                        required
                        minLength={key === 'phone' ? 9 : key === 'address' ? 5 : 2}
                        maxLength={max}
                        autoComplete={auto}
                        type={key === 'phone' ? 'tel' : 'text'}
                        disabled={key === 'phone' && phoneBusy}
                        value={shipping[key]}
                        onChange={(event) =>
                          setShipping((old) => ({ ...old, [key]: event.target.value }))
                        }
                      />
                    </label>
                    {key === 'phone' && !pending && (
                      <PhoneContact
                        phone={shipping.phone}
                        disabled={busy}
                        onBusyChange={setPhoneBusy}
                        onSaved={(verified) =>
                          setShipping((current) => ({ ...current, phone: verified.phone }))
                        }
                      />
                    )}
                  </div>
                ))}
              </fieldset>
            </form>
            <p>
              {quote?.shipping_policy && (
                <>Miễn phí vận chuyển từ {money(quote.shipping_policy.free_from)} sau giảm giá. </>
              )}
              Giá và tồn kho được kiểm tra lại khi đặt đơn.
            </p>
            {missing && (
              <p className="form-error" role="alert">
                Có sản phẩm đã ngừng bán hoặc chưa tải được. Hãy xóa sản phẩm đó khỏi giỏ trước khi
                đặt.
              </p>
            )}
            {pending && (
              <p className="pending-note">
                Một lần đặt hàng đang chờ xác nhận
                {pending.coupon_code ? ' với mã ' + pending.coupon_code : ''}. Tiếp tục để kiểm tra
                đơn này trước nhé.
              </p>
            )}
            {error && (
              <p className="form-error" role="alert">
                {error}
              </p>
            )}
            <Button
              className="full-width"
              type="submit"
              form="checkout-shipping"
              formNoValidate={Boolean(pending)}
              disabled={
                store.cartBusy ||
                missing ||
                previewBusy ||
                phoneBusy ||
                (!pending && (!quote || Boolean(couponError))) ||
                (!pending && !phoneReady) ||
                (!pending && Boolean(code.trim()) && !applied)
              }
              busy={busy}
            >
              {pending ? 'Thử xác nhận lại đơn' : 'Tiếp tục đặt hàng'}
              <ArrowRight size={17} />
            </Button>
            <button className="cart-continue" onClick={() => store.setCartOpen(false)}>
              Mình chọn thêm một chút
            </button>
          </div>
        </>
      ) : (
        <EmptyState title="Giỏ còn trống một chút.">
          Ghé cửa hàng, biết đâu có một món đồ hợp với bạn.
          <Button onClick={() => store.setCartOpen(false)} variant="outline">
            Tiếp tục khám phá <ArrowRight size={16} />
          </Button>
        </EmptyState>
      )}
    </Dialog>
  );
}
