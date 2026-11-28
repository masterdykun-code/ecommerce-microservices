import { cents } from './format.js';
import { searchProductsByName } from './search.js';

export const CATALOG_SORTS = [
  ['selected', 'Mộc chọn cho bạn'],
  ['newest', 'Mới nhất'],
  ['price-up', 'Giá thấp đến cao'],
  ['price-down', 'Giá cao đến thấp'],
  ['name-up', 'Tên A–Z'],
  ['name-down', 'Tên Z–A'],
];
export const PRICE_PRESETS = [
  { label: 'Đến 200.000 ₫', min: '', max: '200000' },
  { label: '200.000 – 500.000 ₫', min: '200000', max: '500000' },
  { label: '500.000 – 1.000.000 ₫', min: '500000', max: '1000000' },
  { label: 'Từ 1.000.000 ₫', min: '1000000', max: '' },
];

export function priceCents(value) {
  if (!/^\d{1,10}(?:\.\d{1,2})?$/.test(String(value))) return null;
  return cents(value);
}

export function validatePriceRange(min, max) {
  if ((min !== '' && priceCents(min) === null) || (max !== '' && priceCents(max) === null)) {
    return 'Nhập giá từ 0 đến 9.999.999.999,99 ₫, tối đa hai chữ số thập phân.';
  }
  if (min !== '' && max !== '' && priceCents(min) > priceCents(max)) {
    return 'Giá thấp nhất không được lớn hơn giá cao nhất.';
  }
  return '';
}

export function readCatalogFilters(params) {
  return {
    query: (params.get('tim') || '').trim().slice(0, 100),
    categories: [
      ...new Set(
        params
          .getAll('danh-muc')
          .map((value) => value.trim())
          .filter(Boolean),
      ),
    ],
    min: params.get('gia-tu') || '',
    max: params.get('gia-den') || '',
    stock: ['con-hang', 'het-hang'].includes(params.get('ton-kho')) ? params.get('ton-kho') : '',
    sort: CATALOG_SORTS.some(([key]) => key === params.get('sap-xep'))
      ? params.get('sap-xep')
      : 'selected',
  };
}

export function updateCatalogParams(params, changes) {
  const next = new URLSearchParams(params);
  const names = {
    query: 'tim',
    categories: 'danh-muc',
    min: 'gia-tu',
    max: 'gia-den',
    stock: 'ton-kho',
    sort: 'sap-xep',
  };
  for (const [field, value] of Object.entries(changes)) {
    const key = names[field];
    if (!key) continue;
    next.delete(key);
    if (Array.isArray(value))
      [...new Set(value)].forEach((item) => {
        if (item) next.append(key, item);
      });
    else if (
      value !== '' &&
      value !== null &&
      value !== undefined &&
      !(field === 'sort' && value === 'selected')
    )
      next.set(key, value);
  }
  next.delete('trang');
  return next;
}

const names = new Intl.Collator('vi', { sensitivity: 'base', numeric: true });
const comparePrice = (a, b) => {
  const left = priceCents(a.price),
    right = priceCents(b.price);
  return left === right ? 0 : left < right ? -1 : 1;
};

export function filterCatalogProducts(products, filters) {
  if (validatePriceRange(filters.min, filters.max)) return [];
  const min = filters.min === '' ? null : priceCents(filters.min);
  const max = filters.max === '' ? null : priceCents(filters.max);
  const result = searchProductsByName(products, filters.query).filter((product) => {
    const price = priceCents(product.price);
    return (
      price !== null &&
      (!filters.categories.length || filters.categories.includes(product.category)) &&
      (min === null || price >= min) &&
      (max === null || price <= max) &&
      (!filters.stock || (filters.stock === 'con-hang' ? product.stock > 0 : product.stock === 0))
    );
  });
  const tie = (a, b) => Number(a.id) - Number(b.id);
  if (filters.sort === 'price-up') result.sort((a, b) => comparePrice(a, b) || tie(a, b));
  if (filters.sort === 'price-down') result.sort((a, b) => comparePrice(b, a) || tie(a, b));
  if (filters.sort === 'name-up') result.sort((a, b) => names.compare(a.name, b.name) || tie(a, b));
  if (filters.sort === 'name-down')
    result.sort((a, b) => names.compare(b.name, a.name) || tie(a, b));
  if (filters.sort === 'newest')
    result.sort(
      (a, b) =>
        (Date.parse(b.created_at) || 0) - (Date.parse(a.created_at) || 0) ||
        Number(b.id) - Number(a.id),
    );
  return result;
}
