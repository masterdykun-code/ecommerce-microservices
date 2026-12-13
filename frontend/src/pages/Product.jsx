import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Leaf,
  Pencil,
  ShoppingBag,
  Star,
  Trash2,
} from 'lucide-react';
import { useStore } from '../Store';
import { errorText, request } from '../lib/api';
import { date, money } from '../lib/format';
import { Button, EmptyState, ProductCard, ProductImage, Quantity, Stars } from '../components/UI';
import { PhotoPicker, ReviewPhotos, withPhotos } from '../components/Photos';

function Reviewer({ item, user }) {
  const mine = user?.id === item.customer_id;
  const name = item.customer_name || (mine && user.full_name) || 'Khách của Mộc';
  return (
    <div className="review-top">
      <div className="review-avatar" aria-hidden="true">
        {name.at(0).toUpperCase()}
      </div>
      <div>
        <b>{name}</b>
        {mine && <span className="muted"> (Bạn)</span>}
        {item.verified_purchase && (
          <span className="verified">
            <Check size={12} />
            Đã mua sản phẩm
          </span>
        )}
      </div>
      <time>{date(item.created_at)}</time>
    </div>
  );
}

function Reviews({ product }) {
  const store = useStore();
  const [items, setItems] = useState([]),
    [summary, setSummary] = useState(null),
    [version, setVersion] = useState(0);
  const [filterRating, setFilterRating] = useState(''),
    [myReview, setMyReview] = useState(null);
  const [rating, setRating] = useState(5),
    [comment, setComment] = useState(''),
    [photos, setPhotos] = useState([]),
    [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(!product.is_sample),
    [more, setMore] = useState(false);
  useEffect(() => {
    if (product.is_sample) return;
    let cancelled = false;
    setLoading(true);
    setError('');
    Promise.all([
      request(
        `/reviews?product_id=${product.id}&limit=20&${filterRating ? 'rating=' + filterRating : ''}`,
      ),
      request(`/reviews/summary?product_id=${product.id}`),
    ])
      .then(([reviews, stats]) => {
        if (!cancelled) {
          setItems(reviews);
          setSummary(stats);
          setMore(reviews.length === 20);
        }
      })
      .catch(() => {
        if (!cancelled) setError('Chưa tải được đánh giá. Bạn thử lại sau nhé.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [product.id, product.is_sample, version, filterRating]);
  useEffect(() => {
    let cancelled = false;
    if (product.is_sample || !store.session) return;
    request('/reviews/mine?product_id=' + product.id, { token: store.session.token })
      .then((item) => {
        if (!cancelled) setMyReview(item);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [product.id, product.is_sample, store.session?.user.id, version]);
  const mine = myReview || items.find((item) => item.customer_id === store.session?.user.id);
  function edit(item) {
    setEditing(item?.id || null);
    setRating(item?.rating || 5);
    setComment(item?.comment || '');
    setPhotos(item?.image_ids || []);
    setError('');
  }
  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const { path, body } = withPhotos(
        editing ? `/reviews/${editing}` : '/reviews',
        {
          ...(editing
            ? { keep_image_ids: photos.filter((photo) => typeof photo === 'string') }
            : { product_id: product.id }),
          rating,
          comment: comment.trim() || null,
        },
        photos,
      );
      const saved = await request(path, {
        method: editing ? 'PATCH' : 'POST',
        token: store.session.token,
        body,
      });
      setMyReview(saved);
      edit(null);
      setVersion((v) => v + 1);
      store.notify('Mộc đã nhận được chia sẻ của bạn.');
    } catch (error) {
      setError(errorText(error));
      if (error.status === 401) store.report(error);
    } finally {
      setBusy(false);
    }
  }
  async function remove(item) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await request(`/reviews/${item.id}`, { method: 'DELETE', token: store.session.token });
      setVersion((v) => v + 1);
      if (item.customer_id === store.session.user.id) {
        setMyReview(null);
        edit(null);
      }
      store.notify('Đã xóa đánh giá.');
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  async function loadMore() {
    setBusy(true);
    try {
      const page = await request(
        `/reviews?product_id=${product.id}&offset=${items.length}&limit=20&${filterRating ? 'rating=' + filterRating : ''}`,
      );
      setItems([...items, ...page]);
      setMore(page.length === 20);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="reviews-section">
      <div className="section-heading">
        <div>
          <p className="eyebrow">NHỮNG CHIA SẺ THẬT</p>
          <h2>Đánh giá và bình luận</h2>
        </div>
        {summary?.total_reviews > 0 && (
          <div className="rating-summary">
            <strong>{Number(summary.average_rating).toFixed(1)}</strong>
            <div>
              <Stars rating={Number(summary.average_rating)} size={16} />
              <span>{summary.total_reviews} đánh giá từ người đã mua</span>
            </div>
          </div>
        )}
      </div>
      {!product.is_sample && (
        <div className="public-review-filters">
          <label>
            Lọc số sao
            <select
              aria-label="Lọc bình luận theo sao"
              value={filterRating}
              onChange={(event) => setFilterRating(event.target.value)}
            >
              <option value="">Tất cả đánh giá</option>
              {[5, 4, 3, 2, 1].map((value) => (
                <option key={value} value={value}>
                  {value} sao
                </option>
              ))}
            </select>
          </label>
          <span>Chia sẻ từ khách đã nhận hàng.</span>
        </div>
      )}
      <div className="reviews-grid">
        <div className="review-list">
          {loading ? (
            <p className="muted">Đang đọc những chia sẻ…</p>
          ) : items.length ? (
            items.map((item) => (
              <article className="review-item" key={item.id}>
                <Reviewer item={item} user={store.session?.user} />
                <Stars rating={item.rating} />
                {item.comment && <p>{item.comment}</p>}
                <ReviewPhotos review={item} />
                {item.reply_comment && (
                  <div className="shop-reply">
                    <b>Phản hồi từ Mộc</b>
                    <p>{item.reply_comment}</p>
                    <small>{date(item.replied_at)}</small>
                  </div>
                )}
                {store.session && (
                  <div className="review-actions">
                    {item.customer_id === store.session.user.id && (
                      <button disabled={busy} onClick={() => edit(item)}>
                        <Pencil size={13} />
                        Sửa
                      </button>
                    )}
                    {(item.customer_id === store.session.user.id ||
                      store.session.user.role === 'admin') && (
                      <button disabled={busy} onClick={() => remove(item)}>
                        <Trash2 size={13} />
                        Xóa
                      </button>
                    )}
                  </div>
                )}
              </article>
            ))
          ) : (
            <div className="review-empty">
              <Stars rating={0} size={22} />
              <h3>Chưa có lời kể nào.</h3>
              <p>Trải nghiệm món đồ này rồi chia sẻ với Mộc nhé.</p>
            </div>
          )}
          {more && (
            <Button busy={busy} variant="outline" onClick={loadMore}>
              Đọc thêm đánh giá
            </Button>
          )}
        </div>
        <div className="review-write">
          {product.is_sample ? (
            <>
              <Leaf size={25} />
              <h3>Một món đồ đang trưng bày.</h3>
              <p>Đánh giá sẽ mở khi sản phẩm chính thức có thể đặt mua.</p>
            </>
          ) : !store.session ? (
            <>
              <h3>Kể Mộc nghe nhé.</h3>
              <p>Đăng nhập để viết đánh giá sau khi nhận hàng.</p>
              <Button variant="outline" onClick={store.openAuth}>
                Đăng nhập <ArrowRight size={16} />
              </Button>
            </>
          ) : mine && !editing ? (
            <>
              <Check size={25} />
              <h3>Cảm ơn lời chia sẻ của bạn.</h3>
              <p>Bạn đã đánh giá món đồ này. Có điều gì mới, bạn có thể sửa lại nhé.</p>
              <Button variant="outline" disabled={busy} onClick={() => edit(mine)}>
                Sửa đánh giá <Pencil size={15} />
              </Button>
            </>
          ) : (
            <form className="form-stack" onSubmit={submit}>
              <h3>{editing ? 'Sửa lời chia sẻ của bạn' : 'Một vài cảm nhận của bạn'}</h3>
              <div className="star-input" role="group" aria-label="Chọn số sao">
                {[1, 2, 3, 4, 5].map((value) => (
                  <button
                    key={value}
                    type="button"
                    aria-label={`${value} sao`}
                    aria-pressed={rating === value}
                    onClick={() => setRating(value)}
                  >
                    <Star size={24} fill={value <= rating ? 'currentColor' : 'none'} />
                  </button>
                ))}
              </div>
              <label>
                Lời chia sẻ / bình luận <span className="muted">(không bắt buộc)</span>
                <textarea
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  maxLength={2000}
                  rows={4}
                  placeholder="Món đồ này có hợp với bạn không?"
                />
              </label>
              <PhotoPicker
                photos={photos}
                onChange={setPhotos}
                reviewId={editing}
                disabled={busy}
              />
              <p className="form-footnote">
                Đánh giá và ảnh sẽ hiển thị công khai dưới tên{' '}
                <b>{store.session.user.full_name || 'Khách của Mộc'}</b>. Bạn có thể đổi tên trong{' '}
                <Link to="/tai-khoan">hồ sơ cá nhân</Link>.
              </p>
              <Button busy={busy} type="submit">
                {editing ? 'Lưu thay đổi' : 'Gửi đánh giá'}
                <ArrowRight size={16} />
              </Button>
              {editing && (
                <button
                  className="subtle-link"
                  type="button"
                  disabled={busy}
                  onClick={() => edit(null)}
                >
                  Thôi, để lần sau
                </button>
              )}
              <p className="form-footnote">Bạn có thể đánh giá sau khi đơn hàng đã giao.</p>
            </form>
          )}
        </div>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

export default function Product() {
  const { id } = useParams(),
    store = useStore();
  const [product, setProduct] = useState(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(''),
    [quantity, setQuantity] = useState(1);
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    setQuantity(1);
    if (id.startsWith('sample-')) {
      const found = store.products.find((item) => String(item.id) === id);
      setProduct(found || null);
      setLoading(store.catalogLoading);
      return;
    }
    request(`/products/${encodeURIComponent(id)}`)
      .then((result) => {
        if (!cancelled) setProduct(result);
      })
      .catch((error) => {
        if (!cancelled) setError(errorText(error));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id, store.products, store.catalogLoading]);
  if (loading)
    return (
      <main className="shell page-loading">
        <div className="loading-line" />
        Đang mở một món đồ của Mộc…
      </main>
    );
  if (error || !product)
    return (
      <main className="shell">
        <EmptyState
          title="Chưa tìm thấy món đồ này."
          action={
            <Link to="/" className="button button-primary">
              Về cửa hàng
            </Link>
          }
        >
          {error || 'Bạn ghé xem những lựa chọn khác nhé.'}
        </EmptyState>
      </main>
    );
  const related = store.products
    .filter((item) => item.id !== product.id && item.category === product.category)
    .slice(0, 4);
  return (
    <main className="product-page shell">
      <Link className="back-link" to="/san-pham">
        <ArrowLeft size={15} />
        Trở lại cửa hàng
      </Link>
      <section className="product-detail">
        <div className="detail-image">
          <ProductImage product={product} fetchPriority="high" />
        </div>
        <div className="detail-copy">
          <p className="eyebrow">{product.category || 'ĐỒ DÙNG HẰNG NGÀY'}</p>
          <h1>{product.name}</h1>
          {product.sku && <p className="muted product-sku">Mã sản phẩm: {product.sku}</p>}
          <div className="detail-price">{money(product.price)}</div>
          <p className="detail-description">
            {product.description || 'Một lựa chọn cho góc nhà và nhịp sống hằng ngày của bạn.'}
          </p>
          <div className={`stock-line${product.stock <= 0 ? ' sold-out' : ''}`}>
            <span />
            {product.is_active === false
              ? 'Sản phẩm đã ngừng bán'
              : product.is_sample
                ? 'Sản phẩm trưng bày mẫu'
                : product.stock > 0
                  ? `Còn ${product.stock} sản phẩm`
                  : 'Món đồ này đang hết hàng'}
          </div>
          <div className="detail-buy">
            <Quantity
              value={quantity}
              max={Math.max(1, product.stock)}
              disabled={
                product.is_sample ||
                product.is_active === false ||
                product.stock <= 0 ||
                store.cartBusy
              }
              onChange={setQuantity}
            />
            <Button
              disabled={product.is_sample || product.is_active === false || product.stock <= 0}
              busy={store.cartBusy}
              onClick={() => store.addToCart(product, quantity)}
            >
              <ShoppingBag size={18} />
              {product.is_active === false
                ? 'Đã ngừng bán'
                : product.is_sample
                  ? 'Chưa mở bán'
                  : 'Thêm vào giỏ'}
            </Button>
          </div>
          <div className="detail-note">
            <Leaf size={18} />
            <p>
              Chọn vì bạn thích. Giữ vì bạn cần.
              <span>Giá và số lượng được xác nhận lại khi đặt hàng.</span>
            </p>
          </div>
        </div>
      </section>
      <Reviews key={product.id + ':' + (store.session?.user.id || '')} product={product} />
      {related.length > 0 && (
        <section className="related-section">
          <div className="section-heading">
            <div>
              <p className="eyebrow">THÊM MỘT CHÚT CẢM HỨNG</p>
              <h2>Có thể bạn cũng thích.</h2>
            </div>
          </div>
          <div className="product-grid">
            {related.map((item) => (
              <ProductCard key={item.id} product={item} />
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
