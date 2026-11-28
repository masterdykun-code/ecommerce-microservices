import { useCallback, useEffect, useState } from 'react';
import { Archive, Pencil, Plus, RefreshCw, RotateCcw } from 'lucide-react';
import { useStore } from '../../Store';
import { request, errorText } from '../../lib/api';
import { money } from '../../lib/format';
import { Button, Dialog, ProductImage } from '../../components/UI';
import ProductEditor from '../../components/ProductEditor';

export default function Products() {
  const store = useStore();
  const [products, setProducts] = useState([]),
    [filter, setFilter] = useState('all');
  const [editing, setEditing] = useState(null),
    [changing, setChanging] = useState(null);
  const [loading, setLoading] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const load = useCallback(
    async (signal) => {
      setLoading(true);
      setError('');
      try {
        const rows = [];
        for (let offset = 0; ; offset += 100) {
          const page = await request(`/products/admin/list?offset=${offset}&limit=100`, {
            token: store.session.token,
            signal,
          });
          rows.push(...page);
          if (page.length < 100) break;
        }
        if (!signal?.aborted) setProducts(rows);
      } catch (failure) {
        if (!signal?.aborted) setError(errorText(failure));
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [store.session.token],
  );
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);
  function saved() {
    setEditing(null);
    load();
    store.refreshProducts();
    store.notify('Đã lưu sản phẩm.');
  }
  async function changeAvailability() {
    setBusy(true);
    setError('');
    try {
      await request(`/products/${changing.id}`, {
        method: changing.is_active ? 'DELETE' : 'PATCH',
        token: store.session.token,
        ...(changing.is_active ? {} : { body: { is_active: true } }),
      });
      setChanging(null);
      load();
      store.refreshProducts();
      store.notify(
        changing.is_active === false ? 'Sản phẩm đã được mở bán lại.' : 'Sản phẩm đã ngừng bán.',
      );
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  const shown = products.filter(
    (item) => filter === 'all' || (filter === 'active' ? item.is_active : !item.is_active),
  );
  return (
    <section className="admin-products">
      <div className="section-heading">
        <div>
          <p className="eyebrow">QUẢN LÝ CỬA HÀNG</p>
          <h1>Sản phẩm</h1>
          <p className="muted">
            {products.filter((p) => p.is_active).length} đang bán ·{' '}
            {products.filter((p) => !p.is_active).length} đã ngừng
          </p>
        </div>
        <Button onClick={() => setEditing({})}>
          <Plus size={17} />
          Thêm sản phẩm
        </Button>
      </div>
      <div className="admin-product-toolbar">
        <label>
          Hiển thị
          <select value={filter} onChange={(event) => setFilter(event.target.value)}>
            <option value="all">Tất cả sản phẩm</option>
            <option value="active">Đang bán</option>
            <option value="inactive">Đã ngừng bán</option>
          </select>
        </label>
        <Button variant="outline" busy={loading} onClick={() => load()}>
          <RefreshCw size={15} />
          Làm mới
        </Button>
      </div>
      {error && !changing && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="admin-table-wrap">
        <table className="admin-table">
          <thead>
            <tr>
              <th>Sản phẩm / SKU</th>
              <th>Danh mục</th>
              <th>Giá bán</th>
              <th>Tồn kho</th>
              <th>Trạng thái</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {shown.map((product) => (
              <tr key={product.id}>
                <td>
                  <div className="admin-product">
                    <ProductImage product={product} />
                    <span>
                      {product.name}
                      <small>{product.sku}</small>
                    </span>
                  </div>
                </td>
                <td>{product.category}</td>
                <td>{money(product.price)}</td>
                <td>{product.stock}</td>
                <td>
                  <span
                    className={'status-tag status-' + (product.is_active ? 'success' : 'muted')}
                  >
                    {product.is_active ? 'Đang bán' : 'Ngừng bán'}
                  </span>
                </td>
                <td>
                  <div className="table-actions">
                    <button
                      className="icon-button"
                      aria-label={'Sửa ' + product.name}
                      onClick={() => setEditing(product)}
                    >
                      <Pencil size={16} />
                    </button>
                    <button
                      className="icon-button"
                      aria-label={(product.is_active ? 'Ngừng bán ' : 'Bán lại ') + product.name}
                      onClick={() => {
                        setChanging(product);
                        setError('');
                      }}
                    >
                      {product.is_active ? <Archive size={16} /> : <RotateCcw size={16} />}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!shown.length && !loading && <p className="admin-empty">Chưa có sản phẩm phù hợp.</p>}
      </div>
      {editing && (
        <ProductEditor
          product={editing}
          token={store.session.token}
          onClose={() => setEditing(null)}
          onSaved={saved}
        />
      )}
      {changing && (
        <Dialog
          title={changing.is_active ? 'Ngừng bán sản phẩm?' : 'Mở bán lại sản phẩm?'}
          onClose={() => setChanging(null)}
        >
          <p className="dialog-description">
            {changing.name}
            {changing.is_active
              ? ' sẽ được ẩn khỏi danh sách bán. Thông tin trong đơn hàng cũ vẫn được giữ.'
              : ' sẽ xuất hiện lại trong cửa hàng.'}
          </p>
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          <div className="dialog-actions">
            <Button variant="outline" onClick={() => setChanging(null)}>
              Quay lại
            </Button>
            <Button busy={busy} onClick={changeAvailability}>
              {changing.is_active ? 'Ngừng bán' : 'Mở bán lại'}
            </Button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
