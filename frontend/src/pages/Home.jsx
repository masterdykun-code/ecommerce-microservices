import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowDown,
  ArrowRight,
  ArrowUpRight,
  Leaf,
  SlidersHorizontal,
  Sparkles,
  Sun,
  X,
} from 'lucide-react';
import { useStore } from '../Store';
import { Button, ProductCard } from '../components/UI';
import { CATEGORIES } from '../lib/format';
import { searchProductsByName } from '../lib/search';

export default function Home() {
  const { products, catalogLoading, sample } = useStore();
  const [params, setParams] = useSearchParams();
  const category = params.get('danh-muc') || '',
    query = params.get('tim') || '',
    sort = params.get('sap-xep') || 'selected';
  const visible = useMemo(() => {
    const items = searchProductsByName(products, query).filter(
      (item) => !category || item.category === category,
    );
    if (sort === 'price-up') items.sort((a, b) => Number(a.price) - Number(b.price));
    if (sort === 'price-down') items.sort((a, b) => Number(b.price) - Number(a.price));
    if (sort === 'newest')
      items.sort(
        (a, b) =>
          String(b.created_at || '').localeCompare(String(a.created_at || '')) ||
          Number(b.id) - Number(a.id),
      );
    return items;
  }, [products, category, query, sort]);
  const categories = [
    ...CATEGORIES,
    ...new Set(products.map((p) => p.category).filter((c) => c && !CATEGORIES.includes(c))),
  ];
  function change(key, value) {
    const next = new URLSearchParams(params);
    next.delete('trang');
    value ? next.set(key, value) : next.delete(key);
    setParams(next, { preventScrollReset: true });
  }
  return (
    <>
      {!query && !category && (
        <section className="hero shell" aria-label="Bộ sưu tập cho ngày thường">
          <div className="hero-copy">
            <span className="eyebrow">
              <span /> CHỌN MỘT CHÚT GIẢN DỊ
            </span>
            <h1>
              Cho những ngày
              <br />
              <em>thật dễ chịu.</em>
            </h1>
            <p>
              Một góc nhà gọn gàng. Một chiếc cốc vừa tay.
              <br className="desktop-break" /> Những món đồ nhỏ, để bạn thấy vui mỗi ngày.
            </p>
            <a className="button button-primary hero-cta" href="#san-pham">
              Khám phá cửa hàng <ArrowUpRight size={19} />
            </a>
            <div className="hero-footnote">
              <span className="little-rule" />
              Ít hơn một chút. Vừa đủ cho mình.
            </div>
          </div>
          <div className="hero-photo">
            <img
              src="/images/home.jpg"
              alt="Góc nhà ngập nắng với bàn gỗ, ghế tựa và cây xanh"
              fetchPriority="high"
            />
            <div className="hero-photo-label">
              <div>
                <span>KHÔNG GIAN SỐNG</span>
                <p>Một góc nhà, chút bình yên.</p>
              </div>
              <a href="#san-pham" aria-label="Khám phá đồ dùng cho góc nhà">
                <ArrowUpRight size={22} />
              </a>
            </div>
          </div>
        </section>
      )}
      <section className="catalog-section shell" id="san-pham">
        <div className="section-heading">
          <div>
            <p className="eyebrow">ĐỒ DÙNG ĐƯỢC MỘC CHỌN</p>
            <h2>{query ? `Kết quả cho “${query}”` : category || 'Lựa chọn cho ngày thường'}</h2>
          </div>
          <Link className="subtle-link" to="/san-pham">
            Ghé xem tất cả <ArrowRight size={16} />
          </Link>
        </div>
        <div className="catalog-toolbar">
          <div className="category-tabs" role="group" aria-label="Danh mục sản phẩm">
            <button className={!category ? 'active' : ''} onClick={() => change('danh-muc', '')}>
              Tất cả
            </button>
            {categories.map((item) => (
              <button
                key={item}
                className={category === item ? 'active' : ''}
                onClick={() => change('danh-muc', item)}
              >
                {item}
              </button>
            ))}
          </div>
          <label className="sort-select">
            <SlidersHorizontal size={14} />
            <span className="sr-only">Sắp xếp sản phẩm</span>
            <select
              aria-label="Sắp xếp sản phẩm"
              value={sort}
              onChange={(e) => change('sap-xep', e.target.value)}
            >
              <option value="selected">Mộc chọn cho bạn</option>
              <option value="newest">Mới nhất</option>
              <option value="price-up">Giá thấp đến cao</option>
              <option value="price-down">Giá cao đến thấp</option>
            </select>
          </label>
        </div>
        {sample && (
          <div className="sample-note">
            <span className="sample-dot" />
            Bạn đang xem bộ sưu tập mẫu. Các sản phẩm này chưa mở bán.
          </div>
        )}
        {query && (
          <div className="search-note">
            {visible.length} lựa chọn dành cho bạn{' '}
            <button onClick={() => change('tim', '')}>
              Xóa tìm kiếm <X size={12} />
            </button>
          </div>
        )}
        <CatalogResults
          key={JSON.stringify([category, query, sort])}
          products={visible}
          loading={catalogLoading}
        />
        {!query && !category && (
          <div className="catalog-bottom">
            <span>Những lựa chọn nhỏ, dùng được mỗi ngày.</span>
            <a href="#chuyen-cua-moc">
              Một chút về Mộc <ArrowDown size={14} />
            </a>
          </div>
        )}
      </section>
      {!query && !category && (
        <>
          <section className="values-strip">
            <div className="shell values-inner">
              <div>
                <Leaf size={25} strokeWidth={1.25} />
                <p>
                  <b>Giản dị mà vừa vặn</b>
                  <span>Những điều nhỏ, không cần cầu kỳ.</span>
                </p>
              </div>
              <div>
                <Sun size={26} strokeWidth={1.25} />
                <p>
                  <b>Dễ dùng mỗi ngày</b>
                  <span>Ghé vào nhịp sống quen thuộc của bạn.</span>
                </p>
              </div>
              <div>
                <Sparkles size={25} strokeWidth={1.25} />
                <p>
                  <b>Một chút riêng cho mình</b>
                  <span>Chọn vì bạn thích, giữ vì bạn cần.</span>
                </p>
              </div>
            </div>
          </section>
          <section className="story shell" id="chuyen-cua-moc">
            <div className="story-photo">
              <img
                src="/images/story.jpg"
                alt="Những nhành hoa trong bình gốm trắng trên một góc bàn"
                loading="lazy"
              />
              <span>MỘC / NHỮNG ĐIỀU NHỎ</span>
            </div>
            <div className="story-copy">
              <p className="eyebrow">CHUYỆN CỦA MỘC</p>
              <h2>
                Không cần nhiều.
                <br />
                <em>Chỉ cần vừa đủ.</em>
              </h2>
              <p>
                Mộc thích một góc bàn gọn gàng, chiếc cốc quen tay và những món đồ có thể ở lại
                trong nhịp sống hằng ngày.
              </p>
              <p>
                Ở đây, chúng mình gom những lựa chọn giản dị. Để bạn tìm thấy một điều hợp với mình,
                rồi mang chút dễ chịu ấy về nhà.
              </p>
              <Link className="text-link" to="/ve-moc">
                Đọc thêm về Mộc
              </Link>
            </div>
          </section>
        </>
      )}
    </>
  );
}

function CatalogResults({ products, loading }) {
  const [limit, setLimit] = useState(8);
  const shown = products.slice(0, limit),
    remaining = products.length - shown.length;
  if (loading)
    return (
      <div className="product-grid" aria-label="Đang tải sản phẩm">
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
      <div className="catalog-empty">
        <h3>Chưa tìm thấy món đồ phù hợp.</h3>
        <p>Bạn thử một từ khóa khác hoặc ghé xem tất cả sản phẩm nhé.</p>
        <Link to="/?#san-pham" className="button button-outline">
          Xem tất cả <ArrowRight size={16} />
        </Link>
      </div>
    );
  return (
    <>
      <div className="product-grid" id="catalog-products">
        {shown.map((product) => (
          <ProductCard key={product.id} product={product} />
        ))}
      </div>
      <div className="catalog-pagination">
        <p role="status" aria-live="polite">
          Đang hiển thị <b>1–{shown.length}</b> / {products.length} sản phẩm
        </p>
        {remaining > 0 && (
          <Button
            variant="outline"
            aria-controls="catalog-products"
            onClick={() => setLimit((previous) => previous + 8)}
          >
            Xem thêm {Math.min(8, remaining)} sản phẩm
            <ArrowDown size={15} />
          </Button>
        )}
      </div>
    </>
  );
}
