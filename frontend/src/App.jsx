import { useEffect } from 'react';
import { Link, Route, Routes, useLocation } from 'react-router-dom';
import { useStore } from './Store';
import { Footer, Header, Information } from './components/Layout';
import { EmptyState, Toast } from './components/UI';
import AuthDialog from './components/AuthDialog';
import CartDrawer from './components/CartDrawer';
import PaymentDialog from './components/PaymentDialog';
import PaymentReturn from './pages/PaymentReturn';
import Home from './pages/Home';
import Product from './pages/Product';
import Products from './pages/Products';
import Orders from './pages/Orders';
import Admin from './pages/Admin';
import Account from './pages/Account';
import About, { Contact } from './pages/About';
import './account.css';

export default function App() {
  const store = useStore(),
    location = useLocation();
  useEffect(() => {
    if (location.hash) {
      requestAnimationFrame(() =>
        document.getElementById(location.hash.slice(1))?.scrollIntoView({ behavior: 'smooth' }),
      );
    } else window.scrollTo({ top: 0, behavior: 'instant' });
  }, [location.pathname, location.hash]);
  return (
    <>
      <a className="skip-link" href="#noi-dung">
        Đến nội dung chính
      </a>
      <Header />
      <div id="noi-dung">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/san-pham" element={<Products />} />
          <Route path="/san-pham/:id" element={<Product />} />
          <Route path="/don-hang" element={<Orders />} />
          <Route path="/thanh-toan/ket-qua" element={<PaymentReturn />} />
          <Route path="/tai-khoan" element={<Account />} />
          <Route path="/quan-ly" element={<Admin />} />
          <Route path="/ve-moc" element={<About />} />
          <Route path="/lien-he" element={<Contact />} />
          <Route
            path="*"
            element={
              <main className="shell">
                <EmptyState
                  title="Mình đi lạc một chút rồi."
                  action={
                    <Link to="/" className="button button-primary">
                      Về cửa hàng
                    </Link>
                  }
                >
                  Trang này không có ở Mộc. Bạn quay lại cửa hàng nhé.
                </EmptyState>
              </main>
            }
          />
        </Routes>
      </div>
      <Footer />
      {store.authOpen && <AuthDialog />}
      {store.cartOpen && <CartDrawer />}
      {store.paymentOrder && <PaymentDialog key={store.paymentOrder.id} />}
      <Information />
      <Toast />
    </>
  );
}
