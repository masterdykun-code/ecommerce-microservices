import test from 'node:test';
import assert from 'node:assert/strict';
import {
  filterCatalogProducts,
  readCatalogFilters,
  updateCatalogParams,
  validatePriceRange,
} from '../src/lib/catalog.js';

const products = [
  {
    id: 1,
    name: 'Cốc gốm Lặng',
    category: 'Đồ dùng hằng ngày',
    price: '185000.00',
    stock: 4,
    created_at: '2026-11-20T12:00:00+07:00',
  },
  {
    id: 2,
    name: 'Cốc nhỏ',
    category: 'Góc làm việc',
    price: '100000.00',
    stock: 0,
    created_at: '2026-11-20T06:00:00Z',
  },
  { id: 3, name: 'Đèn bàn', category: 'Góc làm việc', price: '690000.00', stock: 2 },
  { id: 4, name: 'Cốc lớn', category: 'Đồ dùng hằng ngày', price: '200000.00', stock: 1 },
  { id: 5, name: 'Bình gốm', category: 'Không gian sống', price: '200000.01', stock: 5 },
];
const filters = (query) => readCatalogFilters(new URLSearchParams(query));
const ids = (query, source = products) =>
  filterCatalogProducts(source, filters(query)).map((product) => product.id);

test('multiple categories are ORed while name, price and availability combine with AND', () => {
  const params = new URLSearchParams();
  params.append('danh-muc', 'Góc làm việc');
  params.append('danh-muc', 'Đồ dùng hằng ngày');
  params.set('tim', 'coc');
  params.set('gia-tu', '100000');
  params.set('gia-den', '200000');
  params.set('ton-kho', 'con-hang');
  assert.deepEqual(ids(params), [1, 4]);
  params.set('ton-kho', 'het-hang');
  assert.deepEqual(ids(params), [2]);
});

test('price boundaries include equal endpoints and distinguish one hundredth of a đồng', () => {
  assert.deepEqual(ids('gia-tu=200000&gia-den=200000'), [4]);
  assert.deepEqual(ids('gia-tu=200000.01&gia-den=200000.01'), [5]);
  assert.deepEqual(ids('gia-tu=0&gia-den=0'), []);
  assert.deepEqual(ids('gia-den=200000'), [1, 2, 4]);
});

test('large decimal prices sort and filter without rounding through floating point', () => {
  const source = [
    { id: 1, name: 'A', price: '9999999999.99', stock: 1 },
    { id: 2, name: 'B', price: '9999999999.98', stock: 1 },
    { id: 3, name: 'C', price: '0.01', stock: 1 },
  ];
  assert.deepEqual(ids('gia-tu=9999999999.99&sap-xep=price-up', source), [1]);
  assert.deepEqual(ids('sap-xep=price-up', source), [3, 2, 1]);
});

test('invalid or reversed ranges never silently display every product', () => {
  for (const [min, max] of [
    ['200', '100'],
    ['-1', ''],
    ['NaN', ''],
    ['1e3', ''],
    ['0.001', ''],
    ['10000000000', ''],
  ]) {
    assert.ok(validatePriceRange(min, max));
    assert.deepEqual(ids(new URLSearchParams({ 'gia-tu': min, 'gia-den': max })), []);
  }
  assert.equal(validatePriceRange('', ''), '');
  assert.equal(validatePriceRange('0', '9999999999.99'), '');
});

test('URL edits preserve the other filters, zero boundaries and unrelated query parameters', () => {
  const original = new URLSearchParams(
    'tim=coc&gia-tu=0&gia-den=200000&ton-kho=con-hang&utm_source=share&trang=4',
  );
  const next = updateCatalogParams(original, {
    categories: ['Góc làm việc', 'Đồ dùng hằng ngày', 'Góc làm việc'],
    sort: 'price-up',
  });
  const result = readCatalogFilters(next);
  assert.equal(result.min, '0');
  assert.equal(result.max, '200000');
  assert.equal(result.query, 'coc');
  assert.deepEqual(result.categories, ['Góc làm việc', 'Đồ dùng hằng ngày']);
  assert.equal(result.stock, 'con-hang');
  assert.equal(result.sort, 'price-up');
  assert.equal(next.get('utm_source'), 'share');
  assert.equal(next.has('trang'), false);
  assert.equal(original.get('trang'), '4');
  assert.equal(original.has('danh-muc'), false);
});

test('clearing one filter does not remove the remaining conditions', () => {
  const previous = new URLSearchParams('tim=coc&gia-tu=100000&gia-den=200000&ton-kho=con-hang');
  const result = updateCatalogParams(previous, { min: '', max: '' });
  assert.deepEqual(ids(result), [1, 4]);
  assert.equal(result.has('gia-tu'), false);
  assert.equal(result.get('tim'), 'coc');
  assert.equal(result.get('ton-kho'), 'con-hang');
});

test('newest uses the actual instant across timezone offsets', () => {
  assert.deepEqual(ids('sap-xep=newest').slice(0, 2), [2, 1]);
});

test('equal-price ordering stays deterministic and sorting never mutates the store catalog', () => {
  const source = Object.freeze(products.map((product) => Object.freeze({ ...product })));
  assert.deepEqual(ids('sap-xep=price-down', source), [3, 5, 4, 1, 2]);
  assert.deepEqual(
    source.map((product) => product.id),
    [1, 2, 3, 4, 5],
  );
  assert.deepEqual(ids('', source), [1, 2, 3, 4, 5]);
});

test('missing categories and unmatched names return an empty result', () => {
  assert.deepEqual(ids('danh-muc=Không tồn tại'), []);
  assert.deepEqual(ids('tim=san-pham-khong-co'), []);
  assert.deepEqual(ids('ton-kho=het-hang'), [2]);
});

test('unknown stock/sort values fall back safely and duplicate categories are normalized', () => {
  const parsed = filters('ton-kho=unknown&sap-xep=unknown&danh-muc=A&danh-muc=A&danh-muc=');
  assert.equal(parsed.stock, '');
  assert.equal(parsed.sort, 'selected');
  assert.deepEqual(parsed.categories, ['A']);
});
