import { useState } from 'react';
import { request, errorText } from '../lib/api';
import { CATEGORIES } from '../lib/format';
import { Button, Dialog } from './UI';

export default function ProductEditor({ product, token, onClose, onSaved }) {
  const [image, setImage] = useState(product.image_url || '');
  const [busy, setBusy] = useState(false),
    [uploading, setUploading] = useState(false),
    [error, setError] = useState('');
  async function upload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError('');
    try {
      const body = new FormData();
      body.append('file', file);
      const result = await request('/products/media', { method: 'POST', token, body });
      setImage(result.image_url);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setUploading(false);
      event.target.value = '';
    }
  }
  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    const form = new FormData(event.currentTarget);
    const body = {
      name: String(form.get('name')).trim(),
      sku: String(form.get('sku')).trim().toUpperCase(),
      is_active: form.get('is_active') === 'on',
      category: String(form.get('category')),
      description: String(form.get('description')).trim() || null,
      price: String(form.get('price')),
      stock: Number(form.get('stock')),
      image_url: image.trim() || null,
    };
    if (!body.sku) delete body.sku;
    if (product.id) {
      for (const key of Object.keys(body))
        if (String(body[key] ?? '') === String(product[key] ?? '')) delete body[key];
      if ('stock' in body) body.expected_stock_version = product.stock_version;
    }
    try {
      if (Object.keys(body).length)
        await request(product.id ? `/products/${product.id}` : '/products', {
          method: product.id ? 'PATCH' : 'POST',
          token,
          body,
        });
      onSaved();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={product.id ? 'Sửa sản phẩm' : 'Thêm sản phẩm'}
      onClose={onClose}
      className="admin-dialog"
    >
      <form className="form-stack" onSubmit={submit}>
        <label>
          Tên sản phẩm
          <input name="name" required maxLength={200} defaultValue={product.name} />
        </label>
        <label>
          Mã SKU
          <input
            name="sku"
            minLength={3}
            maxLength={40}
            defaultValue={product.sku}
            placeholder="Để trống để tạo mã tự động"
          />
          <small>Mã riêng của sản phẩm; dùng chữ, số, dấu gạch ngang hoặc gạch dưới.</small>
        </label>
        <div className="form-columns">
          <label>
            Danh mục
            <select name="category" defaultValue={product.category || CATEGORIES[0]}>
              {[...new Set([...CATEGORIES, 'Khác', product.category].filter(Boolean))].map(
                (value) => (
                  <option key={value}>{value}</option>
                ),
              )}
            </select>
          </label>
          <label>
            Tồn kho
            <input
              name="stock"
              type="number"
              min={0}
              max={2147483647}
              step={1}
              required
              defaultValue={product.stock ?? 0}
            />
          </label>
        </div>
        <label>
          Giá bán (đ)
          <input
            name="price"
            type="number"
            min="0.01"
            max="9999999999.99"
            step="0.01"
            required
            defaultValue={product.price}
          />
        </label>
        <label className="admin-checkbox">
          <input name="is_active" type="checkbox" defaultChecked={product.is_active !== false} />
          Đang bán
        </label>
        <label>
          Ảnh sản phẩm
          <input
            name="image_url"
            value={image}
            onChange={(event) => setImage(event.target.value)}
            maxLength={2000}
            placeholder="Đường dẫn ảnh hoặc tải từ máy"
          />
        </label>
        <label>
          Tải ảnh
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            disabled={busy || uploading}
            onChange={upload}
          />
          <small>JPEG, PNG, WebP; tối đa 5 MiB.</small>
        </label>
        {image && <img className="upload-preview" src={image} alt="Xem trước ảnh sản phẩm" />}
        <label>
          Mô tả
          <textarea
            name="description"
            rows={4}
            maxLength={5000}
            defaultValue={product.description || ''}
          />
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <Button busy={busy || uploading} type="submit" className="full-width">
          Lưu sản phẩm
        </Button>
      </form>
    </Dialog>
  );
}
