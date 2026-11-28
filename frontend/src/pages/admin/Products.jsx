import { useState } from 'react';
import { ArrowLeft, Pencil, Plus, Trash2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useStore } from '../../Store';
import { errorText, request } from '../../lib/api';
import { CATEGORIES, money } from '../../lib/format';
import { Button, Dialog, EmptyState, ProductImage } from '../../components/UI';

export default function Products() {
  const store = useStore();
  const [editing, setEditing] = useState(null), [deleting, setDeleting] = useState(null), [busy, setBusy] = useState(false), [error, setError] = useState('');

  const [imageUrl, setImageUrl] = useState(''), [uploading, setUploading] = useState(false);
  function beginEdit(product) { setEditing(product); setImageUrl(product.image_url || ''); setError(''); }
  async function upload(event) {
    const file = event.target.files?.[0]; if (!file) return;
    setUploading(true); setError('');
    try { const body = new FormData(); body.append('file', file); const result = await request('/products/media', { method: 'POST', token: store.session.token, body }); setImageUrl(result.image_url); }
    catch (failure) { setError(errorText(failure)); }
    finally { setUploading(false); event.target.value = ''; }
  }
  if (!store.session || store.session.user.role !== 'admin') return <main className="shell"><EmptyState title="Góc này dành cho người chăm cửa hàng." action={<Link className="button button-primary" to="/">Về cửa hàng</Link>}>Bạn cần tài khoản quản trị để quản lý sản phẩm.</EmptyState></main>;
  const products = store.products.filter(item => !item.is_sample);
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('');
    const form = new FormData(event.currentTarget);
    const payload = { name: String(form.get('name')).trim(), category: String(form.get('category')), description: String(form.get('description')).trim() || null,
      price: String(form.get('price')), stock: Number(form.get('stock')), image_url: String(form.get('image_url')).trim() || null };
    if (editing.id) {
      for (const field of Object.keys(payload)) {
        if (String(payload[field] ?? '') === String(editing[field] ?? '')) delete payload[field];
      }
      if ('stock' in payload) payload.expected_stock_version = editing.stock_version;
      if (!Object.keys(payload).length) { setBusy(false); setEditing(null); return; }
    }
    try { await request(editing.id ? `/products/${editing.id}` : '/products', { method: editing.id ? 'PATCH' : 'POST', token: store.session.token, body: payload }); setEditing(null); store.refreshProducts(); store.notify('Đã lưu thông tin sản phẩm.'); }
    catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }
  async function remove() {
    setBusy(true); setError('');
    try { await request(`/products/${deleting.id}`, { method: 'DELETE', token: store.session.token }); setDeleting(null); store.refreshProducts(); store.notify('Đã xóa sản phẩm.'); }
    catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }
  return <section className="admin-products"><div className="section-heading"><div><p className="eyebrow">CHĂM CHÚT CỬA HÀNG</p><h1>Quản lý sản phẩm</h1><p className="muted">{products.length} sản phẩm trong cửa hàng</p></div><Button onClick={() => beginEdit({})}><Plus size={17}/>Thêm sản phẩm</Button></div><div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>Sản phẩm</th><th>Danh mục</th><th>Giá bán</th><th>Tồn kho</th><th><span className="sr-only">Thao tác</span></th></tr></thead><tbody>{products.map(product => <tr key={product.id}><td><div className="admin-product"><ProductImage product={product}/><span>{product.name}<small>#{product.id}</small></span></div></td><td>{product.category}</td><td>{money(product.price)}</td><td>{product.stock}</td><td><div className="table-actions"><button className="icon-button" aria-label={`Sửa ${product.name}`} onClick={() => beginEdit(product)}><Pencil size={16}/></button><button className="icon-button" aria-label={`Xóa ${product.name}`} onClick={() => { setDeleting(product); setError(''); }}><Trash2 size={16}/></button></div></td></tr>)}</tbody></table>{!products.length && <p className="admin-empty">Cửa hàng chưa có sản phẩm. Thêm lựa chọn đầu tiên cho Mộc nhé.</p>}</div>
    {editing && <Dialog title={editing.id ? 'Chăm chút lại món đồ' : 'Một lựa chọn mới cho cửa hàng'} onClose={() => setEditing(null)} className="admin-dialog"><form className="form-stack" onSubmit={submit}><label>Tên sản phẩm<input name="name" required maxLength={200} defaultValue={editing.name}/></label><div className="form-columns"><label>Danh mục<select name="category" defaultValue={editing.category || CATEGORIES[0]}>{[...new Set([...CATEGORIES, 'Khác', editing.category].filter(Boolean))].map(category => <option key={category}>{category}</option>)}</select></label><label>Tồn kho<input name="stock" type="number" min={0} max={2147483647} step={1} required defaultValue={editing.stock ?? 0}/></label></div><label>Giá bán (VND)<input name="price" type="number" min="0.01" max="9999999999.99" step="0.01" required defaultValue={editing.price}/></label><label>Ảnh sản phẩm<input name="image_url" value={imageUrl} onChange={event => setImageUrl(event.target.value)} placeholder="https://… hoặc /images/mug.jpg" maxLength={2000}/></label><label>Tải ảnh từ máy<input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy || uploading} onChange={upload}/><small>JPEG, PNG hoặc WebP · tối đa 5 MiB</small></label>{imageUrl && <img className="upload-preview" src={imageUrl} alt="Ảnh sản phẩm xem trước"/>}{uploading && <p role="status">Đang tải ảnh…</p>}<label>Mô tả<textarea name="description" rows={4} maxLength={5000} defaultValue={editing.description || ''}/></label>{error && <p className="form-error" role="alert">{error}</p>}<Button busy={busy || uploading} type="submit" className="full-width">Lưu sản phẩm</Button></form></Dialog>}
    {deleting && <Dialog title="Xóa món đồ này?" onClose={() => setDeleting(null)}><p className="dialog-description">“{deleting.name}” sẽ không còn xuất hiện trong cửa hàng.</p>{error && <p className="form-error" role="alert">{error}</p>}<div className="dialog-actions"><Button variant="outline" onClick={() => setDeleting(null)}>Giữ lại</Button><Button busy={busy} onClick={remove}>Xóa sản phẩm</Button></div></Dialog>}
  </section>;
}
