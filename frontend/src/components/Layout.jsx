import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  MessageCircle,
  Leaf,
  Phone,
  LogOut,
  Menu,
  Package,
  Settings2,
  ShoppingBag,
  UserRound,
  X,
} from 'lucide-react';
import { useStore } from '../Store';
import { Brand, Button, Dialog } from './UI';
import { CATEGORIES } from '../lib/format';
import ProductSearch from './ProductSearch';
import { CONTACT } from '../data/contact';

export function Header() {
  const store = useStore(),
    navigate = useNavigate(),
    location = useLocation();
  const [menu, setMenu] = useState(false),
    [account, setAccount] = useState(false);
  useEffect(() => {
    setMenu(false);
    setAccount(false);
  }, [location]);
  const count = store.cart.reduce((sum, item) => sum + item.quantity, 0);
  function orders() {
    store.withUser(() => navigate('/don-hang'), 'Đăng nhập để xem những đơn hàng của bạn.');
  }
  return (
    <>
      <div className="announcement">
        <Leaf size={13} />
        <span>Những điều giản dị, cho ngày thường dễ chịu.</span>
        <Link to="/ve-moc">Chuyện của Mộc</Link>
      </div>
      <header className="site-header">
        <div className="header-inner shell">
          <button
            className="icon-button mobile-menu"
            onClick={() => setMenu(!menu)}
            aria-label={menu ? 'Đóng menu' : 'Mở menu'}
            aria-expanded={menu}
          >
            {menu ? <X size={22} /> : <Menu size={22} />}
          </button>
          <Brand />
          <nav className={menu ? 'main-nav is-open' : 'main-nav'} aria-label="Điều hướng chính">
            <Link to="/" aria-current={location.pathname === '/' ? 'page' : undefined}>
              Cửa hàng
            </Link>
            <Link
              to="/san-pham"
              aria-current={location.pathname.startsWith('/san-pham') ? 'page' : undefined}
            >
              Sản phẩm
            </Link>
            <Link
              to="/ve-moc"
              className="nav-story"
              aria-current={location.pathname === '/ve-moc' ? 'page' : undefined}
            >
              Chuyện của Mộc
            </Link>
            <Link
              to="/lien-he"
              aria-current={location.pathname === '/lien-he' ? 'page' : undefined}
            >
              Liên hệ
            </Link>
            <button onClick={orders}>Đơn hàng</button>
          </nav>
          <ProductSearch />
          <div className="header-actions">
            <div className="account-wrap">
              <button
                className={`icon-button${store.session ? ' has-account' : ''}`}
                onClick={() => (store.session ? setAccount(!account) : store.openAuth())}
                aria-label={store.session ? 'Tài khoản của bạn' : 'Đăng nhập'}
                aria-expanded={store.session ? account : undefined}
              >
                <UserRound size={20} />
              </button>
              {account && store.session && (
                <div className="account-menu">
                  <p>
                    {store.session.user.full_name && (
                      <b className="account-menu-name">{store.session.user.full_name}</b>
                    )}
                    {store.session.user.email}
                  </p>
                  <Link to="/tai-khoan">
                    <UserRound size={16} />
                    Hồ sơ cá nhân
                  </Link>
                  <button onClick={orders}>
                    <Package size={16} />
                    Đơn hàng của tôi
                  </button>
                  {store.session.user.role === 'admin' && (
                    <>
                      <Link to="/quan-ly">
                        <Settings2 size={16} />
                        Trang quản trị
                      </Link>
                      <Link to="/quan-ly?tab=products">
                        <Package size={16} />
                        Quản lý sản phẩm
                      </Link>
                    </>
                  )}
                  <button
                    onClick={() => {
                      setAccount(false);
                      store.openAuth();
                    }}
                  >
                    <Settings2 size={16} />
                    Bảo mật tài khoản
                  </button>
                  <button
                    onClick={async () => {
                      if (await store.signOut()) {
                        setAccount(false);
                        navigate('/');
                      }
                    }}
                  >
                    <LogOut size={16} />
                    Đăng xuất
                  </button>
                </div>
              )}
            </div>
            <button
              className="bag-button"
              onClick={store.openCart}
              aria-label={`Giỏ hàng, ${count} sản phẩm`}
            >
              <ShoppingBag size={21} />
              <span className="bag-label">Giỏ hàng</span>
              <span className="bag-count">{count}</span>
            </button>
          </div>
        </div>
      </header>
    </>
  );
}

export function Footer() {
  const { openAuth, setInfoOpen, session } = useStore();
  return (
    <footer className="footer">
      <div className="shell footer-main">
        <div className="footer-brand">
          <Brand />
          <p>
            Một cửa hàng nhỏ.
            <br />
            Những món đồ cho ngày thường.
          </p>
          <button className="experience-link" onClick={() => setInfoOpen(true)}>
            Phiên bản trải nghiệm <ArrowRight size={13} />
          </button>
        </div>
        <div className="footer-links">
          <h3>Ghé cửa hàng</h3>
          {CATEGORIES.map((category) => (
            <Link key={category} to={`/san-pham?danh-muc=${encodeURIComponent(category)}`}>
              {category}
            </Link>
          ))}
        </div>
        <div className="footer-links">
          <h3>Để Mộc giúp bạn</h3>
          <Link to="/ve-moc">Về Mộc</Link>
          <Link to="/lien-he">Liên hệ</Link>
          <button onClick={() => setInfoOpen(true)}>Hướng dẫn mua hàng</button>
          <Link to="/don-hang">Thanh toán & đơn hàng</Link>
          {session ? (
            <Link to="/tai-khoan">Tài khoản của bạn</Link>
          ) : (
            <button onClick={openAuth}>Tài khoản của bạn</button>
          )}
        </div>
        <div className="footer-contact">
          <h3>Giữ liên lạc</h3>
          <a
            className="footer-contact-phone"
            href={CONTACT.phoneHref}
            aria-label={`Gọi ${CONTACT.phone}`}
          >
            <Phone size={16} aria-hidden="true" />
            {CONTACT.phoneLabel}
          </a>
          <a href={CONTACT.facebookUrl} target="_blank" rel="noopener noreferrer">
            <MessageCircle size={16} aria-hidden="true" />
            Facebook<span className="sr-only"> (mở trong tab mới)</span>
          </a>
          <p>
            Chậm một chút.
            <br /> Chọn điều mình thật sự cần.
          </p>
        </div>
      </div>
      <div className="shell footer-bottom">
        <span>© {new Date().getFullYear()} Mộc. Đồ dùng cho ngày thường.</span>
        <Link to="/ve-moc">Giản dị từ những điều nhỏ.</Link>
      </div>
    </footer>
  );
}

export function Information() {
  const { infoOpen, setInfoOpen } = useStore();
  if (!infoOpen) return null;
  return (
    <Dialog title="Ghé Mộc, thật đơn giản" onClose={() => setInfoOpen(false)}>
      <div className="info-body">
        <p className="muted">
          Cửa hàng đang ở phiên bản trải nghiệm. Các giao dịch chưa thu tiền và chưa có giao hàng
          thật.
        </p>
        <ol className="guide-steps">
          <li>
            <b>Chọn món đồ bạn thích</b>
            <span>Xem sản phẩm, chọn số lượng rồi thêm vào giỏ.</span>
          </li>
          <li>
            <b>Đăng nhập và đặt hàng</b>
            <span>Giá và số hàng được xác nhận lại khi bạn đặt đơn.</span>
          </li>
          <li>
            <b>Thanh toán và theo dõi đơn</b>
            <span>
              Thanh toán qua VNPAY Sandbox, kết quả được cập nhật tự động. Với đơn đã thanh toán
              thành công, bạn có thể viết đánh giá sản phẩm.
            </span>
          </li>
        </ol>
        <Button onClick={() => setInfoOpen(false)} className="full-width">
          Mình đã hiểu <ArrowRight size={17} />
        </Button>
      </div>
    </Dialog>
  );
}
