import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  BarChart3,
  MessageSquare,
  Package,
  TicketPercent,
  CreditCard,
  Users,
} from 'lucide-react';
import { useStore } from '../Store';
import { Button, EmptyState } from '../components/UI';
import Dashboard from './admin/Dashboard';
import Products from './admin/Products';
import Coupons from './admin/Coupons';
import Reviews from './admin/Reviews';
import AdminOrders from './admin/Orders';
import Audit from './admin/Audit';
import Payments from './admin/Payments';
import Returns from './admin/Returns';
import Customers from './admin/Customers';
import '../admin.css';

const tabs = [
  ['overview', 'Tổng quan', BarChart3],
  ['products', 'Sản phẩm', Package],
  ['orders', 'Đơn hàng', Package],
  ['customers', 'Khách hàng', Users],
  ['returns', 'Đổi trả', Package],
  ['payments', 'Thanh toán', CreditCard],
  ['coupons', 'Mã giảm giá', TicketPercent],
  ['reviews', 'Đánh giá', MessageSquare],
  ['audit', 'Nhật ký', BarChart3],
];
export default function Admin() {
  const store = useStore();
  const [params, setParams] = useSearchParams();
  const selected = tabs.some((tab) => tab[0] === params.get('tab'))
    ? params.get('tab')
    : 'overview';
  if (store.restoring)
    return <main className="shell page-loading">Đang xác nhận quyền quản trị…</main>;
  if (!store.session || store.session.user.role !== 'admin')
    return (
      <main className="shell">
        <EmptyState
          title="Khu quản trị cửa hàng"
          action={
            !store.session ? (
              <Button onClick={store.openAuth}>Đăng nhập quản trị</Button>
            ) : (
              <Link to="/" className="button button-primary">
                Về cửa hàng
              </Link>
            )
          }
        >
          Bạn cần tài khoản quản trị để xem dữ liệu vận hành.
        </EmptyState>
      </main>
    );
  return (
    <main className="shell admin-console">
      <div className="console-heading">
        <div>
          <Link to="/" className="back-link">
            <ArrowLeft size={14} />
            Trở lại cửa hàng
          </Link>
          <p className="eyebrow">MỘC / QUẢN TRỊ CỬA HÀNG</p>
        </div>
        <span className="console-account">{store.session.user.email}</span>
      </div>
      <div className="console-layout">
        <nav className="console-nav" aria-label="Quản trị cửa hàng">
          {tabs.map(([key, label, Icon]) => (
            <button
              key={key}
              className={selected === key ? 'selected' : ''}
              aria-current={selected === key ? 'page' : undefined}
              onClick={() => setParams({ tab: key })}
            >
              <Icon size={18} />
              {label}
            </button>
          ))}
          <p>
            Chăm chút cửa hàng,
            <br />
            từ những điều nhỏ.
          </p>
        </nav>
        <div className="console-content" key={selected}>
          {selected === 'overview' ? (
            <Dashboard />
          ) : selected === 'products' ? (
            <Products />
          ) : selected === 'audit' ? (
            <Audit />
          ) : selected === 'payments' ? (
            <Payments />
          ) : selected === 'returns' ? (
            <Returns />
          ) : selected === 'orders' ? (
            <AdminOrders />
          ) : selected === 'customers' ? (
            <Customers />
          ) : selected === 'coupons' ? (
            <Coupons />
          ) : (
            <Reviews />
          )}
        </div>
      </div>
    </main>
  );
}
