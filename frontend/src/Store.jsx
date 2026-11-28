import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { allProducts, errorText, request } from './lib/api';
import { load, save } from './lib/storage';
import sampleCatalog from './data/catalog.json';

const Store = createContext(null);
export const useStore = () => useContext(Store);

export function StoreProvider({ children }) {
  const [session, setSession] = useState(null);
  const sessionRef = useRef(null),
    authIntent = useRef(null),
    cartLock = useRef(false);
  const [restoring, setRestoring] = useState(true);
  const [products, setProducts] = useState([]),
    [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogVersion, setCatalogVersion] = useState(0),
    [sample, setSample] = useState(false);
  const [cart, setCart] = useState([]),
    [cartBusy, setCartBusy] = useState(false),
    [cartOpen, setCartOpen] = useState(false);
  const [authOpen, setAuthOpen] = useState(false),
    [authMessage, setAuthMessage] = useState('');
  const [paymentOrder, setPaymentOrder] = useState(null),
    [notice, setNotice] = useState(null);
  const [orderVersion, setOrderVersion] = useState(0),
    [infoOpen, setInfoOpen] = useState(false);
  const notify = (message, type = 'success') => setNotice({ message, type, id: Date.now() });
  const refreshProducts = () => setCatalogVersion((value) => value + 1);
  const refreshOrders = () => setOrderVersion((value) => value + 1);

  function remember(next) {
    sessionRef.current = next;
    setSession(next);
    save('session', next ? { token: next.token } : null);
  }
  function updateUser(user, token = sessionRef.current?.token) {
    const active = sessionRef.current;
    if (active && active.token === token && active.user.id === user.id)
      remember({ ...active, user });
  }
  async function updateProfile(fields) {
    const active = sessionRef.current;
    if (!active) throw new Error('Bạn cần đăng nhập để cập nhật hồ sơ.');
    const user = await request('/auth/me', { method: 'PATCH', token: active.token, body: fields });
    if (sessionRef.current?.token !== active.token)
      throw new Error('Phiên đăng nhập đã thay đổi. Vui lòng tải lại hồ sơ.');
    const deliveryFields = ['full_name', 'phone', 'address', 'city'].filter(
      (field) => field in fields,
    );
    if (deliveryFields.length) {
      const cached = load('shipping:' + user.id) || {};
      for (const field of deliveryFields) cached[field] = user[field] || '';
      save('shipping:' + user.id, cached);
    }
    updateUser(user, active.token);
    return user;
  }
  function forgetSession() {
    remember(null);
    setCart([]);
    setCartOpen(false);
  }
  async function signOut(remote = true) {
    const active = sessionRef.current;
    if (remote && active) {
      try {
        await request('/auth/logout', { method: 'POST', token: active.token });
      } catch (error) {
        if (error.status !== 401) {
          notify(errorText(error), 'error');
          return false;
        }
      }
    }
    forgetSession();
    return true;
  }
  function report(error) {
    if (error.status === 401) forgetSession();
    notify(errorText(error), 'error');
  }
  function withUser(action, message = 'Đăng nhập để tiếp tục cùng Mộc nhé.') {
    if (sessionRef.current) return action(sessionRef.current);
    authIntent.current = action;
    setAuthMessage(message);
    setAuthOpen(true);
  }
  function openAuth() {
    authIntent.current = null;
    setAuthMessage('');
    setAuthOpen(true);
  }
  async function refreshCart(active = sessionRef.current) {
    if (!active) {
      setCart([]);
      return [];
    }
    const result = await request('/cart', { token: active.token });
    const rows = await Promise.all(
      result.items.map(async (item) => {
        try {
          return { ...item, product: await request(`/products/${item.product_id}`) };
        } catch {
          return { ...item, product: null };
        }
      }),
    );
    if (sessionRef.current?.user.id === active.user.id) setCart(rows);
    return rows;
  }
  async function authenticated(token) {
    const user = await request('/auth/me', { token });
    const next = { token, user };
    remember(next);
    setAuthOpen(false);
    try {
      await refreshCart(next);
    } catch (error) {
      report(error);
    }
    const action = authIntent.current;
    authIntent.current = null;
    if (action) await action(next);
  }
  function addToCart(product, quantity = 1) {
    if (product.is_sample) return;
    if (product.is_active === false) {
      notify('Sản phẩm đã ngừng bán.', 'error');
      return;
    }
    return withUser(async (active) => {
      if (cartLock.current) return;
      cartLock.current = true;
      setCartBusy(true);
      try {
        const remote = await request('/cart', { token: active.token });
        const previous = remote.items.find((item) => item.product_id === product.id)?.quantity || 0;
        await request(`/cart/items/${product.id}`, {
          method: 'PUT',
          token: active.token,
          body: { quantity: previous + quantity },
        });
        await refreshCart(active);
        notify(`Đã thêm ${product.name} vào giỏ.`);
      } catch (error) {
        report(error);
        refreshProducts();
      } finally {
        cartLock.current = false;
        setCartBusy(false);
      }
    }, 'Đăng nhập để thêm món đồ này vào giỏ của bạn.');
  }
  async function changeQuantity(productId, quantity) {
    const active = sessionRef.current;
    if (!active || cartLock.current) return;
    cartLock.current = true;
    setCartBusy(true);
    try {
      await request(`/cart/items/${productId}`, {
        method: quantity <= 0 ? 'DELETE' : 'PUT',
        token: active.token,
        ...(quantity > 0 ? { body: { quantity } } : {}),
      });
      await refreshCart(active);
    } catch (error) {
      report(error);
    } finally {
      cartLock.current = false;
      setCartBusy(false);
    }
  }
  async function clearCart() {
    const active = sessionRef.current;
    if (!active || cartLock.current) return;
    cartLock.current = true;
    setCartBusy(true);
    try {
      await request('/cart', { method: 'DELETE', token: active.token });
      setCart([]);
      notify('Giỏ hàng đã được dọn gọn.');
    } catch (error) {
      report(error);
    } finally {
      cartLock.current = false;
      setCartBusy(false);
    }
  }
  function openCart() {
    return withUser(async (active) => {
      setCartOpen(true);
      try {
        await refreshCart(active);
      } catch (error) {
        report(error);
      }
    }, 'Đăng nhập để xem giỏ hàng của bạn.');
  }

  useEffect(() => {
    let cancelled = false;
    const saved = load('session');
    if (!saved?.token) {
      setRestoring(false);
      return;
    }
    request('/auth/me', { token: saved.token })
      .then(async (user) => {
        if (cancelled) return;
        const active = { token: saved.token, user };
        remember(active);
        try {
          await refreshCart(active);
        } catch {
          /* Cart can be retried separately. */
        }
      })
      .catch((error) => {
        if (!cancelled && error.status === 401) remember(null);
      })
      .finally(() => {
        if (!cancelled) setRestoring(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setCatalogLoading(true);
    allProducts(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        setSample(items.length === 0);
        setProducts(
          items.length ? items : sampleCatalog.map((item) => ({ ...item, is_sample: true })),
        );
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setSample(true);
          setProducts(sampleCatalog.map((item) => ({ ...item, is_sample: true })));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setCatalogLoading(false);
      });
    return () => controller.abort();
  }, [catalogVersion]);
  useEffect(() => {
    if (notice) {
      const timer = setTimeout(() => setNotice(null), 4200);
      return () => clearTimeout(timer);
    }
  }, [notice]);

  return (
    <Store.Provider
      value={{
        session,
        restoring,
        products,
        catalogLoading,
        sample,
        refreshProducts,
        cart,
        cartBusy,
        cartOpen,
        setCartOpen,
        openCart,
        refreshCart,
        addToCart,
        changeQuantity,
        clearCart,
        authOpen,
        setAuthOpen,
        authMessage,
        openAuth,
        authenticated,
        withUser,
        signOut,
        updateUser,
        updateProfile,
        paymentOrder,
        setPaymentOrder,
        orderVersion,
        refreshOrders,
        notice,
        setNotice,
        notify,
        report,
        infoOpen,
        setInfoOpen,
      }}
    >
      {children}
    </Store.Provider>
  );
}
