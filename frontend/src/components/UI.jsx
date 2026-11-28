import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, LoaderCircle, Minus, Plus, ShoppingBag, Star, X } from 'lucide-react';
import { useStore } from '../Store';
import { money } from '../lib/format';

export function Brand({ light = false }) {
  return (
    <Link to="/" className={`brand${light ? ' brand-light' : ''}`} aria-label="Mộc — về trang chủ">
      mộc<span>.</span>
      <svg viewBox="0 0 32 32" aria-hidden="true">
        <path
          d="M16 15C5-3-6 12 14 18c-15 5-3 20 3 3 8 14 21 1 3-5C36 8 23-4 16 15Z"
          fill="currentColor"
        />
      </svg>
    </Link>
  );
}
export function Button({
  children,
  busy,
  disabled,
  className = '',
  variant = 'primary',
  ...props
}) {
  return (
    <button
      className={`button button-${variant} ${className}`}
      {...props}
      disabled={busy || disabled}
    >
      {busy && <LoaderCircle size={17} className="spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
export function Dialog({ title, children, onClose, className = '', ariaLabel }) {
  const ref = useRef(null);
  useEffect(() => {
    const node = ref.current;
    node.showModal();
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previous;
      if (node.open) node.close();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={`dialog ${className}`}
      aria-label={ariaLabel || title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="dialog-inside">
        <div className="dialog-header">
          <h2>{title}</h2>
          <button className="icon-button" onClick={onClose} aria-label="Đóng">
            <X size={21} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export function ProductImage({ product, className = '', ...props }) {
  return (
    <img
      className={className}
      src={product?.image_url || '/images/placeholder.svg'}
      alt={product?.name || 'Ảnh sản phẩm'}
      onError={(event) => {
        if (!event.currentTarget.dataset.fallback) {
          event.currentTarget.dataset.fallback = '1';
          event.currentTarget.src = '/images/placeholder.svg';
        }
      }}
      {...props}
    />
  );
}
export function Quantity({ value, onChange, max = 2147483647, disabled = false }) {
  return (
    <div className="quantity">
      <button
        onClick={() => onChange(value - 1)}
        disabled={disabled || value <= 1}
        aria-label="Giảm số lượng"
      >
        <Minus size={15} />
      </button>
      <span aria-live="polite">{value}</span>
      <button
        onClick={() => onChange(value + 1)}
        disabled={disabled || value >= max}
        aria-label="Tăng số lượng"
      >
        <Plus size={15} />
      </button>
    </div>
  );
}
export function Stars({ rating = 0, size = 14 }) {
  return (
    <span className="stars" aria-label={`${rating} trên 5 sao`}>
      {Array.from({ length: 5 }, (_, i) => (
        <Star key={i} size={size} fill={i < Math.round(rating) ? 'currentColor' : 'none'} />
      ))}
    </span>
  );
}
export function EmptyState({ title, children, action }) {
  return (
    <div className="empty-state">
      <div className="empty-icon">
        <ShoppingBag size={30} strokeWidth={1.2} />
      </div>
      <h2>{title}</h2>
      <div className="empty-description">{children}</div>
      {action}
    </div>
  );
}
export function ProductCard({ product }) {
  const { addToCart, cartBusy } = useStore();
  return (
    <article className="product-card">
      <div className="product-photo">
        <Link to={`/san-pham/${product.id}`} aria-label={`Xem ${product.name}`}>
          <ProductImage product={product} loading="lazy" />
        </Link>
        {product.stock <= 0 && <span className="product-badge">Hết hàng</span>}
        <button
          className="quick-add"
          aria-label={`Thêm ${product.name} vào giỏ`}
          title={product.is_sample ? 'Sản phẩm đang trưng bày mẫu' : 'Thêm vào giỏ'}
          disabled={cartBusy || product.stock <= 0 || product.is_sample}
          onClick={() => addToCart(product)}
        >
          <Plus size={19} />
        </button>
      </div>
      <p className="product-category">{product.category || 'Đồ dùng hằng ngày'}</p>
      <div className="product-line">
        <h3>
          <Link to={`/san-pham/${product.id}`}>{product.name}</Link>
        </h3>
        <span>{money(product.price)}</span>
      </div>
    </article>
  );
}
export function Toast() {
  const { notice, setNotice } = useStore();
  if (!notice) return null;
  return (
    <div
      className={`toast toast-${notice.type}`}
      role={notice.type === 'error' ? 'alert' : 'status'}
    >
      {notice.type === 'success' && <Check size={18} />}
      <span>{notice.message}</span>
      <button onClick={() => setNotice(null)} aria-label="Đóng thông báo">
        <X size={16} />
      </button>
    </div>
  );
}
export function TextLink({ to, children, ...props }) {
  return (
    <Link to={to} className="text-link" {...props}>
      {children}
      <ArrowRight size={16} />
    </Link>
  );
}
