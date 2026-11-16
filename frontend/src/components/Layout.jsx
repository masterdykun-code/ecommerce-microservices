import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, Leaf, LogOut, Menu, Package, Search, Settings2, ShoppingBag, UserRound, X } from 'lucide-react';
import { useStore } from '../Store';
import { Brand, Button, Dialog } from './UI';
import { CATEGORIES } from '../lib/format';

export function Header() {
  const store = useStore(), navigate = useNavigate(), location = useLocation();
  const [query, setQuery] = useState(''), [menu, setMenu] = useState(false), [account, setAccount] = useState(false);
  useEffect(() => { setMenu(false); setAccount(false); setQuery(new URLSearchParams(location.search).get('tim') || ''); }, [location]);
  const count = store.cart.reduce((sum, item) => sum + item.quantity, 0);
  function search(event) { event.preventDefault(); navigate('/?' + new URLSearchParams(query.trim() ? { tim: query.trim() } : {}) + '#san-pham'); }
  function orders() { store.withUser(() => navigate('/don-hang'), 'Đăng nhập để xem những đơn hàng của bạn.'); }
  return <>
    <div className="announcement"><Leaf size={13}/><span>Những điều giản dị, cho ngày thường dễ chịu.</span><a href="/#chuyen-cua-moc">Chuyện của Mộc <ArrowRight size={12}/></a></div>
    <header className="site-header"><div className="header-inner shell">
      <button className="icon-button mobile-menu" onClick={() => setMenu(!menu)} aria-label={menu ? 'Đóng menu' : 'Mở menu'} aria-expanded={menu}>{menu ? <X size={22}/> : <Menu size={22}/>}</button>
      <Brand/>
      <nav className={menu ? 'main-nav is-open' : 'main-nav'} aria-label="Điều hướng chính"><Link to="/#san-pham">Cửa hàng</Link><Link to="/#chuyen-cua-moc">Chuyện của Mộc</Link><button onClick={orders}>Đơn hàng</button></nav>
      <form className="header-search" role="search" onSubmit={search}><Search size={16}/><input aria-label="Tìm sản phẩm" placeholder="Bạn đang tìm gì?" value={query} onChange={e => setQuery(e.target.value)} maxLength={100}/><button className="sr-only" type="submit">Tìm kiếm</button></form>
      <div className="header-actions"><div className="account-wrap"><button className={`icon-button${store.session ? ' has-account' : ''}`} onClick={() => store.session ? setAccount(!account) : store.openAuth()} aria-label={store.session ? 'Tài khoản của bạn' : 'Đăng nhập'} aria-expanded={store.session ? account : undefined}><UserRound size={20}/></button>
        {account && store.session && <div className="account-menu"><p>{store.session.user.email}</p><button onClick={orders}><Package size={16}/>Đơn hàng của tôi</button>{store.session.user.role === 'admin' && <><Link to="/quan-ly"><Settings2 size={16}/>Trang quản trị</Link><Link to="/quan-ly?tab=products"><Package size={16}/>Quản lý sản phẩm</Link></>}<button onClick={() => { store.signOut(); setAccount(false); navigate('/'); }}><LogOut size={16}/>Đăng xuất</button></div>}
      </div><button className="bag-button" onClick={store.openCart} aria-label={`Giỏ hàng, ${count} sản phẩm`}><ShoppingBag size={21}/><span className="bag-label">Giỏ hàng</span><span className="bag-count">{count}</span></button></div>
    </div></header>
  </>;
}

export function Footer() {
  const { openAuth, setInfoOpen } = useStore();
  return <footer className="footer"><div className="shell footer-main"><div className="footer-brand"><Brand/><p>Một cửa hàng nhỏ.<br/>Những món đồ cho ngày thường.</p><button className="experience-link" onClick={() => setInfoOpen(true)}>Phiên bản trải nghiệm <ArrowRight size={13}/></button></div>
    <div className="footer-links"><h3>Ghé cửa hàng</h3>{CATEGORIES.map(category => <Link key={category} to={`/?danh-muc=${encodeURIComponent(category)}#san-pham`}>{category}</Link>)}</div>
    <div className="footer-links"><h3>Để Mộc giúp bạn</h3><button onClick={() => setInfoOpen(true)}>Hướng dẫn mua hàng</button><Link to="/don-hang">Thanh toán & đơn hàng</Link><button onClick={openAuth}>Tài khoản của bạn</button></div>
    <div className="footer-note"><Leaf size={23} strokeWidth={1.3}/><p>Chậm một chút.<br/>Chọn điều mình thật sự cần.</p></div>
    </div><div className="shell footer-bottom"><span>© {new Date().getFullYear()} Mộc. Đồ dùng cho ngày thường.</span><Link to="/#chuyen-cua-moc">Giản dị từ những điều nhỏ.</Link></div></footer>;
}

export function Information() {
  const { infoOpen, setInfoOpen } = useStore();
  if (!infoOpen) return null;
  return <Dialog title="Ghé Mộc, thật đơn giản" onClose={() => setInfoOpen(false)}><div className="info-body"><p className="muted">Cửa hàng đang ở phiên bản trải nghiệm. Các giao dịch chưa thu tiền và chưa có giao hàng thật.</p>
    <ol className="guide-steps"><li><b>Chọn món đồ bạn thích</b><span>Xem sản phẩm, chọn số lượng rồi thêm vào giỏ.</span></li><li><b>Đăng nhập và đặt hàng</b><span>Giá và số hàng được xác nhận lại khi bạn đặt đơn.</span></li><li><b>Thử thanh toán, rồi kể Mộc nghe</b><span>Bạn có thể thử kết quả thành công hoặc thất bại. Với đơn đã thanh toán thành công, bạn có thể viết đánh giá sản phẩm.</span></li></ol>
    <Button onClick={() => setInfoOpen(false)} className="full-width">Mình đã hiểu <ArrowRight size={17}/></Button></div></Dialog>;
}
