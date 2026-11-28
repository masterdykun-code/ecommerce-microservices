import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, ChevronDown, Search, X } from 'lucide-react';
import { useStore } from '../Store';
import { money } from '../lib/format';
import { normalizeSearch, searchProductsByName } from '../lib/search';
import { ProductImage } from './UI';

const PAGE_SIZE = 8;

export default function ProductSearch() {
  const { products, catalogLoading, sample } = useStore();
  const location = useLocation(),
    navigate = useNavigate();
  const listId = useId(),
    formRef = useRef(null),
    inputRef = useRef(null),
    listRef = useRef(null);
  const [query, setQuery] = useState(() => new URLSearchParams(location.search).get('tim') || '');
  const [open, setOpen] = useState(false),
    [active, setActive] = useState(-1),
    [limit, setLimit] = useState(PAGE_SIZE);
  const normalized = normalizeSearch(query);
  const matches = useMemo(
    () => (normalized ? searchProductsByName(products, query) : []),
    [products, query, normalized],
  );
  const suggestions = matches.slice(0, limit),
    expanded = open && Boolean(normalized);
  const resultsUrl =
    '/san-pham' + (query.trim() ? '?' + new URLSearchParams({ tim: query.trim() }) : '');

  useEffect(() => {
    setQuery(new URLSearchParams(location.search).get('tim') || '');
    setOpen(false);
    setActive(-1);
    setLimit(PAGE_SIZE);
  }, [location]);
  useEffect(() => {
    const closeOutside = (event) => {
      if (!formRef.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener('pointerdown', closeOutside);
    return () => document.removeEventListener('pointerdown', closeOutside);
  }, []);
  useEffect(() => {
    if (expanded && active >= 0)
      listRef.current
        ?.querySelector(`[data-index="${active}"]`)
        ?.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  }, [active, expanded]);

  function change(value) {
    setQuery(value);
    setOpen(true);
    setActive(-1);
    setLimit(PAGE_SIZE);
  }
  function submit(event) {
    event.preventDefault();
    setOpen(false);
    setActive(-1);
    navigate(resultsUrl);
  }
  function keyDown(event) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      setOpen(false);
      setActive(-1);
      return;
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (!normalized) return;
      event.preventDefault();
      setOpen(true);
      if (suggestions.length && !catalogLoading) {
        const direction = event.key === 'ArrowDown' ? 1 : -1;
        setActive((previous) =>
          !expanded || previous < 0
            ? direction === 1
              ? 0
              : suggestions.length - 1
            : (previous + direction + suggestions.length) % suggestions.length,
        );
      }
    }
    if (
      event.key === 'Enter' &&
      expanded &&
      active >= 0 &&
      suggestions[active] &&
      !catalogLoading
    ) {
      event.preventDefault();
      setOpen(false);
      navigate(`/san-pham/${suggestions[active].id}`);
    }
  }

  return (
    <form
      className="header-search"
      role="search"
      ref={formRef}
      onSubmit={submit}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <Search size={16} aria-hidden="true" />
      <input
        ref={inputRef}
        type="search"
        role="combobox"
        aria-label="Tìm sản phẩm"
        placeholder="Bạn đang tìm gì?"
        autoComplete="off"
        aria-autocomplete="list"
        aria-expanded={expanded}
        aria-controls={expanded ? listId : undefined}
        aria-activedescendant={
          expanded && !catalogLoading && suggestions[active]
            ? `${listId}-${suggestions[active].id}`
            : undefined
        }
        value={query}
        onClick={() => setOpen(true)}
        onFocus={() => setOpen(true)}
        onChange={(event) => change(event.target.value)}
        onKeyDown={keyDown}
        maxLength={100}
      />
      {query && (
        <button
          type="button"
          className="search-clear"
          aria-label="Xóa từ khóa tìm kiếm"
          onClick={() => {
            change('');
            inputRef.current?.focus();
          }}
        >
          <X size={13} />
        </button>
      )}
      <button className="sr-only" type="submit">
        Tìm kiếm
      </button>
      {expanded && (
        <div className="search-suggestions">
          <div className="search-suggestions-heading">
            <span>Gợi ý theo tên sản phẩm</span>
            {!catalogLoading && <small>{matches.length} kết quả</small>}
          </div>
          {sample && <p className="search-sample-note">Bộ sưu tập mẫu · chưa mở bán</p>}
          {catalogLoading && (
            <p className="search-suggestions-message" role="status">
              Đang tìm sản phẩm…
            </p>
          )}
          {!catalogLoading && !matches.length && (
            <p className="search-suggestions-message" role="status">
              Chưa có sản phẩm khớp tên. Bạn thử từ khóa khác nhé.
            </p>
          )}
          <ul
            className="search-suggestion-list"
            id={listId}
            role="listbox"
            aria-label="Sản phẩm gợi ý"
            aria-busy={catalogLoading}
            ref={listRef}
          >
            {!catalogLoading &&
              suggestions.map((product, index) => (
                <li key={product.id} role="presentation">
                  <Link
                    role="option"
                    aria-label={product.name}
                    id={`${listId}-${product.id}`}
                    data-index={index}
                    aria-selected={active === index}
                    tabIndex={-1}
                    className={active === index ? 'is-active' : ''}
                    to={`/san-pham/${product.id}`}
                    onMouseEnter={() => setActive(index)}
                    onClick={() => setOpen(false)}
                  >
                    <ProductImage product={product} alt="" loading="lazy" />
                    <span>
                      <strong>{product.name}</strong>
                      <small>
                        {product.stock > 0
                          ? product.category || 'Đồ dùng hằng ngày'
                          : 'Tạm hết hàng'}
                      </small>
                    </span>
                    <b>{money(product.price)}</b>
                  </Link>
                </li>
              ))}
          </ul>
          {!catalogLoading && matches.length > suggestions.length && (
            <button
              type="button"
              className="search-suggestions-more"
              onClick={() => setLimit((previous) => previous + PAGE_SIZE)}
            >
              Xem thêm {Math.min(PAGE_SIZE, matches.length - suggestions.length)} sản phẩm
              <ChevronDown size={14} />
            </button>
          )}
          <Link className="search-suggestions-all" to={resultsUrl} onClick={() => setOpen(false)}>
            Xem kết quả tìm kiếm
            <ArrowRight size={15} />
          </Link>
        </div>
      )}
    </form>
  );
}
