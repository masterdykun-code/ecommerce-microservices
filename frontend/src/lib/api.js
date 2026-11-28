import { parseRetryAfter } from './retryAfter.js';

export class ApiError extends Error {
  constructor(status, payload) {
    const detail = payload?.detail;
    super(typeof detail === 'string' ? detail : detail?.message || 'Không thể hoàn tất yêu cầu.');
    this.status = status;
    this.payload = payload;
    this.retryAfter = null;
    this.deliveryMode = null;
    this.orderId =
      detail && typeof detail === 'object' && !Array.isArray(detail) ? detail.order_id : null;
    this.orderStatus =
      detail && typeof detail === 'object' && !Array.isArray(detail) ? detail.order_status : null;
  }
}

export async function request(path, { token, method = 'GET', body, headers = {}, signal } = {}) {
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  if (signal?.aborted) controller.abort();
  signal?.addEventListener('abort', onAbort, { once: true });
  const timeout = setTimeout(() => controller.abort(), 22000);
  try {
    const response = await fetch(path, {
      method,
      signal: controller.signal,
      headers: {
        ...(body !== undefined && !(body instanceof FormData)
          ? { 'Content-Type': 'application/json' }
          : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
      ...(body !== undefined
        ? { body: body instanceof FormData ? body : JSON.stringify(body) }
        : {}),
    });
    let payload = null;
    if (response.status !== 204) {
      try {
        payload = await response.json();
      } catch {
        /* The gateway may be unreachable or misconfigured. */
      }
    }
    if (!response.ok) {
      const error = new ApiError(response.status, payload);
      error.retryAfter = parseRetryAfter(response.headers.get('Retry-After'));
      error.deliveryMode = response.headers.get('X-Email-Delivery');
      throw error;
    }
    if (response.status !== 204 && payload === null)
      throw new ApiError(502, { detail: 'Phản hồi chưa đầy đủ. Vui lòng thử lại.' });
    return payload;
  } catch (error) {
    if (signal?.aborted) throw error;
    if (error instanceof ApiError) throw error;
    throw new ApiError(503, {
      detail: 'Cửa hàng đang mất kết nối. Vui lòng thử lại sau một chút.',
    });
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener('abort', onAbort);
  }
}

export function errorText(error) {
  if (/[À-ỹĐđ]/.test(error.message)) return error.message;
  if (error.message === 'EMAIL_NOT_VERIFIED')
    return 'Vui lòng xác thực email bằng mã trước khi đăng nhập.';
  if (/Invalid email or password/i.test(error.message)) return 'Email hoặc mật khẩu chưa đúng.';
  if (error.status === 401) return 'Phiên đăng nhập đã hết. Bạn đăng nhập lại nhé.';
  if (error.status === 429) return 'Bạn thử hơi nhanh rồi. Vui lòng chờ một phút rồi thử lại.';
  if (error.status === 422)
    return 'Một vài thông tin chưa hợp lệ. Bạn kiểm tra lại các ô đã nhập nhé.';
  if (error.status === 404) return 'Mục này không còn tồn tại hoặc bạn không có quyền truy cập.';
  if (/paid order|purchase/i.test(error.message))
    return 'Bạn cần thanh toán sản phẩm này trước khi viết đánh giá.';
  if (/already reviewed|review.*already exists/i.test(error.message))
    return 'Bạn đã đánh giá sản phẩm này. Hãy sửa đánh giá hiện có nhé.';
  if (/stock|quantity exceeds/i.test(error.message))
    return 'Số lượng bạn chọn vượt quá số hàng còn lại. Vui lòng cập nhật giỏ.';
  if (/different payment outcome/i.test(error.message))
    return 'Đơn này đã có kết quả thử nghiệm khác. Hãy tiếp tục với lựa chọn ban đầu.';
  if (/already registered/i.test(error.message))
    return 'Email này đã được đăng ký. Bạn thử đăng nhập nhé.';
  if (error.status === 403) return 'Tài khoản của bạn chưa được thực hiện thao tác này.';
  if (error.status >= 500)
    return 'Chưa nhận được xác nhận từ cửa hàng. Vui lòng thử lại; thao tác đang chờ vẫn được giữ.';
  if (error.status === 409)
    return 'Thông tin đã thay đổi hoặc thao tác đã được xử lý. Hãy làm mới để kiểm tra.';
  return 'Chưa thể thực hiện thao tác. Bạn thử lại sau nhé.';
}

export async function allProducts(signal) {
  let items = [],
    offset = 0;
  while (true) {
    const page = await request(`/products?offset=${offset}&limit=100`, { signal });
    if (!Array.isArray(page)) throw new ApiError(502, { detail: 'Invalid catalog' });
    items.push(...page);
    if (page.length < 100) return items;
    offset += page.length;
  }
}
