import { useEffect, useState } from 'react';
import { MessageSquare, Pencil, Search, Trash2 } from 'lucide-react';
import { useStore } from '../../Store';
import { errorText, request } from '../../lib/api';
import { date } from '../../lib/format';
import { Button, Dialog, Stars } from '../../components/UI';
import { ReviewPhotos } from '../../components/Photos';

export default function Reviews() {
  const store = useStore();
  const [filters, setFilters] = useState({ product_id: '', rating: '', has_reply: '', search: '' }),
    [query, setQuery] = useState('');
  const [page, setPage] = useState(null),
    [offset, setOffset] = useState(0),
    [version, setVersion] = useState(0),
    [loading, setLoading] = useState(true),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const [reply, setReply] = useState(null),
    [removing, setRemoving] = useState(null),
    [formError, setFormError] = useState('');
  const products = store.products.filter((product) => !product.is_sample);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    const params = new URLSearchParams({ offset, limit: 25 });
    for (const [key, value] of Object.entries(filters)) if (value !== '') params.set(key, value);
    request('/reviews/admin/list?' + params, {
      token: store.session.token,
      signal: controller.signal,
    })
      .then(setPage)
      .catch((error) => {
        if (!controller.signal.aborted) setError(errorText(error));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [store.session.token, filters, offset, version]);
  function filter(key, value) {
    setFilters({ ...filters, [key]: value });
    setOffset(0);
  }
  async function saveReply(event) {
    event.preventDefault();
    setBusy(true);
    setFormError('');
    try {
      await request('/reviews/' + reply.id + '/reply', {
        method: 'PUT',
        token: store.session.token,
        body: { comment: new FormData(event.currentTarget).get('comment') },
      });
      setReply(null);
      setVersion((value) => value + 1);
      store.notify('Đã lưu phản hồi của cửa hàng.');
    } catch (error) {
      setFormError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  async function removeReply(item) {
    setBusy(true);
    setError('');
    try {
      await request('/reviews/' + item.id + '/reply', {
        method: 'DELETE',
        token: store.session.token,
      });
      setVersion((value) => value + 1);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  async function removeReview() {
    setBusy(true);
    setFormError('');
    try {
      await request('/reviews/' + removing.id, { method: 'DELETE', token: store.session.token });
      setRemoving(null);
      setVersion((value) => value + 1);
      store.notify('Đã xóa đánh giá.');
    } catch (error) {
      setFormError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  const productName = (id) =>
    products.find((product) => product.id === id)?.name || 'Sản phẩm #' + id;
  return (
    <section>
      <div className="section-heading console-page-title">
        <div>
          <p className="eyebrow">LẮNG NGHE KHÁCH HÀNG</p>
          <h1>Đánh giá & bình luận</h1>
          <p className="muted">Theo dõi trải nghiệm thật và phản hồi từ cửa hàng.</p>
        </div>
        <span className="console-count">{page?.total ?? '—'} đánh giá</span>
      </div>
      <div className="console-info">
        <MessageSquare size={19} />
        <p>
          Khách đã thanh toán được viết đánh giá. Phản hồi của cửa hàng hiển thị riêng và giữ nguyên
          số sao, nội dung của khách.
        </p>
      </div>
      <div className="review-admin-filters">
        <label>
          <span>Sản phẩm</span>
          <select
            aria-label="Lọc đánh giá theo sản phẩm"
            value={filters.product_id}
            onChange={(event) => filter('product_id', event.target.value)}
          >
            <option value="">Tất cả sản phẩm</option>
            {products.map((product) => (
              <option key={product.id} value={product.id}>
                {product.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Số sao</span>
          <select
            aria-label="Lọc đánh giá theo sao"
            value={filters.rating}
            onChange={(event) => filter('rating', event.target.value)}
          >
            <option value="">Tất cả số sao</option>
            {[5, 4, 3, 2, 1].map((value) => (
              <option key={value} value={value}>
                {value} sao
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Phản hồi</span>
          <select
            aria-label="Lọc trạng thái phản hồi"
            value={filters.has_reply}
            onChange={(event) => filter('has_reply', event.target.value)}
          >
            <option value="">Tất cả</option>
            <option value="false">Chưa phản hồi</option>
            <option value="true">Đã phản hồi</option>
          </select>
        </label>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            filter('search', query.trim());
          }}
        >
          <Search size={15} />
          <input
            aria-label="Tìm nội dung bình luận"
            placeholder="Tìm bình luận…"
            value={query}
            maxLength={100}
            onChange={(event) => setQuery(event.target.value)}
          />
          <button type="submit">Tìm</button>
        </form>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {loading && <p className="console-loading">Đang tải đánh giá…</p>}
      <div className="admin-review-list">
        {page?.items.map((item) => (
          <article className="admin-review-card" key={item.id}>
            <div className="admin-review-heading">
              <div>
                <a href={'/san-pham/' + item.product_id}>{productName(item.product_id)}</a>
                <strong className="review-author">{item.customer_name || 'Khách của Mộc'}</strong>
                <p>
                  <span className="verified">Khách đã mua</span> · {date(item.created_at)}
                </p>
              </div>
              <Stars rating={item.rating} size={15} />
            </div>
            {item.comment && <p className="customer-comment">{item.comment}</p>}
            <ReviewPhotos review={item} />
            {item.reply_comment && (
              <div className="shop-reply">
                <b>Phản hồi từ Mộc</b>
                <p>{item.reply_comment}</p>
                <small>{date(item.replied_at)}</small>
              </div>
            )}
            <div className="admin-review-actions">
              <Button
                variant="outline"
                onClick={() => {
                  setReply(item);
                  setFormError('');
                }}
              >
                <Pencil size={14} />
                {item.reply_comment ? 'Sửa phản hồi' : 'Phản hồi khách'}
              </Button>
              {item.reply_comment && (
                <button className="subtle-link" disabled={busy} onClick={() => removeReply(item)}>
                  Xóa phản hồi
                </button>
              )}
              <button
                className="subtle-link danger-link"
                onClick={() => {
                  setRemoving(item);
                  setFormError('');
                }}
              >
                <Trash2 size={14} />
                Xóa đánh giá
              </button>
            </div>
          </article>
        ))}
      </div>
      {!loading && !page?.items.length && (
        <div className="console-empty">
          <MessageSquare size={29} />
          <h2>Chưa có đánh giá phù hợp</h2>
          <p>Những bình luận từ khách đã mua sẽ xuất hiện tại đây.</p>
        </div>
      )}
      {page && page.total > 25 && (
        <div className="console-pagination">
          <Button
            variant="outline"
            disabled={!offset || loading}
            onClick={() => setOffset(Math.max(0, offset - 25))}
          >
            Trang trước
          </Button>
          <span>
            {offset + 1}–{Math.min(offset + 25, page.total)} / {page.total}
          </span>
          <Button
            variant="outline"
            disabled={offset + 25 >= page.total || loading}
            onClick={() => setOffset(offset + 25)}
          >
            Trang sau
          </Button>
        </div>
      )}
      {reply && (
        <Dialog title="Phản hồi từ cửa hàng" onClose={() => setReply(null)}>
          <p className="reply-context">
            {reply.customer_name || 'Khách của Mộc'} · {productName(reply.product_id)} ·{' '}
            {reply.rating} sao
            <br />
            {reply.comment}
          </p>
          <ReviewPhotos review={reply} />
          <form className="form-stack" onSubmit={saveReply}>
            <label>
              Nội dung phản hồi
              <textarea
                name="comment"
                required
                maxLength={2000}
                rows={5}
                defaultValue={reply.reply_comment || ''}
              />
            </label>
            {formError && (
              <p className="form-error" role="alert">
                {formError}
              </p>
            )}
            <Button busy={busy} type="submit" className="full-width">
              Lưu phản hồi
            </Button>
          </form>
        </Dialog>
      )}
      {removing && (
        <Dialog title="Xóa đánh giá này?" onClose={() => setRemoving(null)}>
          <p className="dialog-description">
            Đánh giá và phản hồi kèm theo sẽ được gỡ khỏi sản phẩm. Dùng thao tác này cho nội dung
            vi phạm hoặc không liên quan; không dùng để loại bỏ đánh giá chỉ vì số sao thấp.
          </p>
          {formError && (
            <p className="form-error" role="alert">
              {formError}
            </p>
          )}
          <div className="dialog-actions">
            <Button variant="outline" onClick={() => setRemoving(null)}>
              Giữ lại
            </Button>
            <Button busy={busy} onClick={removeReview}>
              Xác nhận xóa
            </Button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
