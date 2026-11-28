import { useEffect, useId, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Search, SlidersHorizontal, X } from 'lucide-react';
import { useStore } from '../Store';
import { Button, Dialog, ProductCard } from '../components/UI';
import { CATEGORIES, money } from '../lib/format';
import {
  CATALOG_SORTS,
  PRICE_PRESETS,
  filterCatalogProducts,
  readCatalogFilters,
  updateCatalogParams,
  validatePriceRange,
} from '../lib/catalog';
import '../catalog.css';

export default function Products() {
  const { products, catalogLoading, sample } = useStore();
  const [params, setParams] = useSearchParams();
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filters = useMemo(() => readCatalogFilters(params), [params]);
  const result = useMemo(() => filterCatalogProducts(products, filters), [products, filters]);
  const categories = useMemo(
    () => [
      ...new Set([
        ...CATEGORIES,
        ...products.map((product) => product.category).filter(Boolean),
        ...filters.categories,
      ]),
    ],
    [products, filters.categories],
  );
  const categoryCounts = useMemo(() => {
    const counts = new Map();
    filterCatalogProducts(products, { ...filters, categories: [] }).forEach((product) =>
      counts.set(product.category, (counts.get(product.category) || 0) + 1),
    );
    return counts;
  }, [products, filters]);
  const priceError = validatePriceRange(filters.min, filters.max);
  const chips = [
    ...(filters.query
      ? [{ key: 'query', label: `Tên: ${filters.query}`, clear: { query: '' } }]
      : []),
    ...filters.categories.map((category) => ({
      key: 'category:' + category,
      label: category,
      clear: { categories: filters.categories.filter((value) => value !== category) },
    })),
    ...(filters.min || filters.max
      ? [
          {
            key: 'price',
            label: priceError
              ? 'Khoảng giá chưa hợp lệ'
              : filters.min && filters.max
                ? `${money(filters.min)} – ${money(filters.max)}`
                : filters.min
                  ? `Từ ${money(filters.min)}`
                  : `Đến ${money(filters.max)}`,
            clear: { min: '', max: '' },
          },
        ]
      : []),
    ...(filters.stock
      ? [
          {
            key: 'stock',
            label: filters.stock === 'con-hang' ? 'Còn hàng' : 'Hết hàng',
            clear: { stock: '' },
          },
        ]
      : []),
  ];
  useEffect(() => {
    const previous = document.title;
    document.title = 'Sản phẩm — Mộc';
    return () => {
      document.title = previous;
    };
  }, []);
  function change(changes) {
    setParams(updateCatalogParams(params, changes), { preventScrollReset: true });
  }
  function clear() {
    setParams(filters.sort === 'selected' ? {} : { 'sap-xep': filters.sort }, {
      preventScrollReset: true,
    });
  }
  const filterProps = {
    filters,
    categories,
    categoryCounts,
    change,
    clear,
    hasFilters: chips.length > 0,
  };
  return (
    <main className="catalog-page shell">
      <nav className="catalog-breadcrumb" aria-label="Đường dẫn trang">
        <Link to="/">Trang chủ</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">Sản phẩm</span>
      </nav>
      <div className="catalog-page-heading">
        <div>
          <p className="catalog-eyebrow">ĐỒ DÙNG CHO NGÀY THƯỜNG</p>
          <h1>Tất cả sản phẩm</h1>
        </div>
        <p>
          Tìm một món đồ vừa ý,
          <br /> cho góc nhỏ của riêng bạn.
        </p>
      </div>
      <div className="catalog-layout">
        <aside className="catalog-sidebar" aria-label="Bộ lọc sản phẩm">
          <div className="catalog-sidebar-heading">
            <h2>
              <SlidersHorizontal size={18} aria-hidden="true" />
              Bộ lọc
            </h2>
            <button type="button" disabled={!chips.length} onClick={clear}>
              Xóa tất cả
            </button>
          </div>
          <CatalogFilters {...filterProps} />
        </aside>
        <section
          className="catalog-results"
          aria-label="Danh sách sản phẩm"
          id="ket-qua-san-pham"
          aria-busy={catalogLoading}
        >
          <div className="catalog-result-toolbar">
            <div className="catalog-result-info">
              <button
                type="button"
                className="catalog-open-filters"
                aria-label="Bộ lọc"
                aria-description={`${chips.length} điều kiện đang áp dụng`}
                aria-haspopup="dialog"
                onClick={() => setFiltersOpen(true)}
              >
                <SlidersHorizontal size={17} aria-hidden="true" />
                Bộ lọc{chips.length > 0 && <span aria-hidden="true">{chips.length}</span>}
              </button>
              <p className="catalog-result-count" role="status" aria-live="polite">
                {catalogLoading ? (
                  'Đang tải sản phẩm…'
                ) : (
                  <>
                    <b>{result.length}</b> sản phẩm
                  </>
                )}
              </p>
            </div>
            <label className="catalog-sort">
              <span>Sắp xếp</span>
              <select
                aria-label="Sắp xếp danh sách sản phẩm"
                value={filters.sort}
                onChange={(event) => change({ sort: event.target.value })}
              >
                {CATALOG_SORTS.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {chips.length > 0 && (
            <div className="catalog-active-filters" aria-label="Bộ lọc đang áp dụng">
              {chips.map((chip) => (
                <button
                  type="button"
                  key={chip.key}
                  onClick={() => change(chip.clear)}
                  aria-label={`Bỏ lọc ${chip.label}`}
                >
                  {chip.label}
                  <X size={13} aria-hidden="true" />
                </button>
              ))}
              <button className="catalog-clear-filters" type="button" onClick={clear}>
                Xóa bộ lọc
              </button>
            </div>
          )}
          {sample && (
            <p className="catalog-sample-note">
              Bạn đang xem bộ sưu tập mẫu. Các sản phẩm này chưa mở bán.
            </p>
          )}
          {priceError && (
            <p className="catalog-range-alert" role="alert">
              {priceError} Bạn có thể sửa khoảng giá hoặc bỏ điều kiện giá bên trên.
            </p>
          )}
          <CatalogResults
            key={params.toString()}
            products={result}
            loading={catalogLoading}
            clear={clear}
          />
        </section>
      </div>
      {filtersOpen && (
        <Dialog
          title="Lọc sản phẩm"
          className="catalog-filter-dialog"
          onClose={() => setFiltersOpen(false)}
        >
          <CatalogFilters
            {...filterProps}
            onDone={() => {
              setFiltersOpen(false);
              requestAnimationFrame(() =>
                document.getElementById('ket-qua-san-pham')?.scrollIntoView({ block: 'start' }),
              );
            }}
          />
        </Dialog>
      )}
    </main>
  );
}

function CatalogFilters({
  filters,
  categories,
  categoryCounts,
  change,
  clear,
  hasFilters,
  onDone,
}) {
  const id = useId();
  const [query, setQuery] = useState(filters.query),
    [min, setMin] = useState(filters.min),
    [max, setMax] = useState(filters.max),
    [error, setError] = useState('');
  useEffect(() => {
    setQuery(filters.query);
  }, [filters.query]);
  useEffect(() => {
    setMin(filters.min);
    setMax(filters.max);
    setError('');
  }, [filters.min, filters.max]);
  function toggleCategory(category) {
    change({
      categories: filters.categories.includes(category)
        ? filters.categories.filter((value) => value !== category)
        : [...filters.categories, category],
    });
  }
  function selectPrice(nextMin, nextMax) {
    setMin(nextMin);
    setMax(nextMax);
    setError('');
    change({ min: nextMin, max: nextMax });
  }
  function applyPrice(event) {
    event?.preventDefault();
    const problem = validatePriceRange(min, max);
    setError(problem);
    if (!problem) change({ min, max });
  }
  function finish() {
    const problem = validatePriceRange(min, max);
    setError(problem);
    if (problem) return;
    change({ query: query.trim(), min, max });
    onDone();
  }
  function reset() {
    setQuery('');
    setMin('');
    setMax('');
    setError('');
    clear();
  }
  return (
    <div className="catalog-filter-panel">
      <div className="catalog-filter-fields">
        {onDone && (
          <button
            className="catalog-mobile-reset"
            type="button"
            disabled={!hasFilters && !query && !min && !max}
            onClick={reset}
          >
            Xóa tất cả bộ lọc
          </button>
        )}
        <form
          className="catalog-name-filter"
          role="search"
          aria-label="Tìm trong danh sách sản phẩm"
          onSubmit={(event) => {
            event.preventDefault();
            change({ query: query.trim() });
          }}
        >
          <label htmlFor={`${id}-name`}>Tên sản phẩm</label>
          <div>
            <input
              id={`${id}-name`}
              type="search"
              placeholder="Bạn đang tìm món gì?"
              maxLength={100}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <button type="submit" aria-label="Tìm theo tên sản phẩm">
              <Search size={17} aria-hidden="true" />
            </button>
          </div>
        </form>
        <fieldset className="catalog-filter-group">
          <legend>Danh mục</legend>
          <p className="catalog-filter-hint">Có thể chọn nhiều danh mục</p>
          {categories.map((category) => (
            <label className="catalog-filter-option" key={category}>
              <input
                type="checkbox"
                checked={filters.categories.includes(category)}
                onChange={() => toggleCategory(category)}
              />
              <span>{category}</span>
              <small>{categoryCounts.get(category) || 0}</small>
            </label>
          ))}
        </fieldset>
        <fieldset className="catalog-filter-group">
          <legend>Khoảng giá</legend>
          <label className="catalog-filter-option">
            <input
              type="radio"
              name={`${id}-price`}
              checked={!min && !max}
              onChange={() => selectPrice('', '')}
            />
            <span>Tất cả mức giá</span>
          </label>
          {PRICE_PRESETS.map((preset, index) => (
            <label className="catalog-filter-option" key={index}>
              <input
                type="radio"
                name={`${id}-price`}
                checked={min === preset.min && max === preset.max}
                onChange={() => selectPrice(preset.min, preset.max)}
              />
              <span>{preset.label}</span>
            </label>
          ))}
          <form className="catalog-price-form" onSubmit={applyPrice} noValidate>
            <div className="catalog-price-inputs">
              <label htmlFor={`${id}-min`}>
                Từ (₫)
                <input
                  id={`${id}-min`}
                  type="number"
                  inputMode="decimal"
                  min="0"
                  max="9999999999.99"
                  step="0.01"
                  placeholder="0"
                  value={min}
                  onChange={(event) => {
                    setMin(event.target.value);
                    setError('');
                  }}
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? `${id}-price-error` : undefined}
                />
              </label>
              <span aria-hidden="true">–</span>
              <label htmlFor={`${id}-max`}>
                Đến (₫)
                <input
                  id={`${id}-max`}
                  type="number"
                  inputMode="decimal"
                  min="0"
                  max="9999999999.99"
                  step="0.01"
                  placeholder="Bất kỳ"
                  value={max}
                  onChange={(event) => {
                    setMax(event.target.value);
                    setError('');
                  }}
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? `${id}-price-error` : undefined}
                />
              </label>
            </div>
            <Button type="submit" variant="outline" className="catalog-apply-price">
              Áp dụng giá
            </Button>
            {error && (
              <p id={`${id}-price-error`} className="catalog-price-error" role="alert">
                {error}
              </p>
            )}
          </form>
        </fieldset>
        <fieldset className="catalog-filter-group">
          <legend>Tình trạng sản phẩm</legend>
          {[
            ['', 'Tất cả sản phẩm'],
            ['con-hang', 'Còn hàng'],
            ['het-hang', 'Hết hàng'],
          ].map(([value, label]) => (
            <label className="catalog-filter-option" key={value}>
              <input
                type="radio"
                name={`${id}-stock`}
                checked={filters.stock === value}
                onChange={() => change({ stock: value })}
              />
              <span>{label}</span>
            </label>
          ))}
        </fieldset>
      </div>
      {onDone && (
        <div className="catalog-filter-footer">
          <Button type="button" className="full-width" onClick={finish}>
            Xem kết quả
          </Button>
        </div>
      )}
    </div>
  );
}

function CatalogResults({ products, loading, clear }) {
  const [limit, setLimit] = useState(8);
  if (loading)
    return (
      <div className="product-grid catalog-page-grid" aria-label="Đang tải sản phẩm">
        {Array.from({ length: 8 }, (_, index) => (
          <div className="product-skeleton" key={index}>
            <div />
            <span />
            <span />
          </div>
        ))}
      </div>
    );
  if (!products.length)
    return (
      <div className="catalog-page-empty">
        <Search size={32} strokeWidth={1.2} aria-hidden="true" />
        <h2>Chưa có món đồ phù hợp.</h2>
        <p>Thử nới khoảng giá hoặc bỏ bớt điều kiện để xem thêm lựa chọn.</p>
        <Button type="button" variant="outline" onClick={clear}>
          Xóa bộ lọc
        </Button>
      </div>
    );
  const shown = products.slice(0, limit),
    remaining = products.length - shown.length;
  return (
    <>
      <div className="product-grid catalog-page-grid">
        {shown.map((product) => (
          <ProductCard key={product.id} product={product} />
        ))}
      </div>
      <div className="catalog-pagination catalog-page-more">
        <p role="status">
          Đang hiển thị <b>1–{shown.length}</b> / {products.length} sản phẩm
        </p>
        {remaining > 0 && (
          <Button type="button" variant="outline" onClick={() => setLimit((value) => value + 8)}>
            Xem thêm {Math.min(8, remaining)} sản phẩm
          </Button>
        )}
      </div>
    </>
  );
}
