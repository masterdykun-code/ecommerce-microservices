import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  LockKeyhole,
  MapPin,
  Package,
  ShieldCheck,
  UserRound,
} from 'lucide-react';
import { useStore } from '../Store';
import { errorText, request } from '../lib/api';
import { vietnamToday } from '../lib/adminDates';
import { Button, EmptyState } from '../components/UI';
import PhoneContact from '../components/PhoneContact';
import { normalizePhone } from '../lib/phone';

const fields = ['full_name', 'phone', 'date_of_birth', 'address', 'city'];
const asForm = (user) => Object.fromEntries(fields.map((key) => [key, user?.[key] || '']));

export default function Account() {
  const store = useStore(),
    user = store.session?.user;
  const [form, setForm] = useState(() => asForm(user)),
    [baseline, setBaseline] = useState(() => asForm(user));
  const [loading, setLoading] = useState(true),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [saved, setSaved] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    if (!store.session) {
      setLoading(false);
      return;
    }
    const token = store.session.token;
    setLoading(true);
    setError('');
    request('/auth/me', { token, signal: controller.signal })
      .then((fresh) => {
        if (controller.signal.aborted) return;
        store.updateUser(fresh, token);
        const value = asForm(fresh);
        setForm(value);
        setBaseline(value);
      })
      .catch((failure) => {
        if (controller.signal.aborted) return;
        setError(errorText(failure));
        if (failure.status === 401) store.report(failure);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [store.session?.token]);
  const [phoneBusy, setPhoneBusy] = useState(false);
  const phoneNeedsVerification =
    Boolean(user?.phone) && normalizePhone(form.phone) !== normalizePhone(user.phone);
  const dirty = fields.some((key) => form[key] !== baseline[key]);
  const name = user?.full_name || 'Tài khoản của bạn';
  const initials = user?.full_name
    ? user.full_name
        .split(/\s+/)
        .filter(Boolean)
        .slice(-2)
        .map((part) => part[0])
        .join('')
    : user?.email?.[0] || 'M';
  function change(key, value) {
    setForm((previous) => ({ ...previous, [key]: value }));
    setSaved(false);
  }
  async function submit(event) {
    event.preventDefault();
    if (busy || phoneBusy || phoneNeedsVerification || !dirty || loading) return;
    setBusy(true);
    setError('');
    setSaved(false);
    try {
      const payload = Object.fromEntries(
        fields
          .filter((key) => form[key] !== baseline[key])
          .map((key) => [key, form[key].trim() || null]),
      );
      const updated = await store.updateProfile(payload),
        value = asForm(updated);
      setForm(value);
      setBaseline(value);
      setSaved(true);
    } catch (failure) {
      setError(errorText(failure));
      if (failure.status === 401) store.report(failure);
    } finally {
      setBusy(false);
    }
  }
  if (store.restoring) return <main className="shell page-loading">Đang mở hồ sơ của bạn…</main>;
  if (!user)
    return (
      <main className="shell account-page">
        <EmptyState
          title="Một góc nhỏ của riêng bạn."
          action={
            <Button onClick={store.openAuth}>
              Đăng nhập <ArrowRight size={16} />
            </Button>
          }
        >
          Đăng nhập để cập nhật hồ sơ và thông tin nhận hàng.
        </EmptyState>
      </main>
    );
  return (
    <main className="shell profile-page">
      <Link className="back-link" to="/">
        <ArrowLeft size={15} />
        Trở lại cửa hàng
      </Link>
      <div className="profile-heading">
        <p className="eyebrow">TÀI KHOẢN CỦA BẠN</p>
        <h1>Hồ sơ cá nhân</h1>
        <p className="muted">Một vài thông tin để Mộc chăm sóc bạn tốt hơn.</p>
      </div>
      <div className="profile-layout">
        <aside className="profile-sidebar">
          <div className="profile-identity">
            <span className="profile-avatar" aria-hidden="true">
              {initials.toUpperCase()}
            </span>
            <h2>{name}</h2>
            <p>{user.email}</p>
            {user.is_email_verified && (
              <span className="profile-verified">
                <ShieldCheck size={13} />
                Email đã xác thực
              </span>
            )}
          </div>
          <nav aria-label="Tài khoản">
            <span className="profile-nav-current" aria-current="page">
              <UserRound size={17} />
              Hồ sơ cá nhân
            </span>
            <Link to="/don-hang">
              <Package size={17} />
              Đơn hàng của tôi
              <ArrowRight size={14} />
            </Link>
            <button onClick={store.openAuth}>
              <LockKeyhole size={17} />
              Bảo mật tài khoản
              <ArrowRight size={14} />
            </button>
          </nav>
          <p className="profile-sidebar-note">
            Thông tin nhận hàng được điền sẵn khi bạn đặt đơn tiếp theo.
          </p>
        </aside>
        <section className="profile-panel" aria-label="Cập nhật hồ sơ">
          <div className="profile-panel-heading">
            <h2>Thông tin của bạn</h2>
            <p>Bạn có thể thay đổi các thông tin bên dưới bất cứ lúc nào.</p>
          </div>
          <form onSubmit={submit} className="profile-form form-stack" aria-busy={loading || busy}>
            <fieldset disabled={loading || busy}>
              <legend className="sr-only">Thông tin cá nhân</legend>
              <div className="profile-form-grid">
                <div className="profile-field">
                  <label htmlFor="profile-name">Họ và tên</label>
                  <input
                    id="profile-name"
                    aria-describedby="profile-name-info"
                    autoComplete="name"
                    name="full_name"
                    minLength={2}
                    maxLength={120}
                    value={form.full_name}
                    onChange={(event) => change('full_name', event.target.value)}
                    placeholder="Tên bạn muốn Mộc gọi"
                  />
                  <small id="profile-name-info" className="muted">
                    Tên này sẽ hiển thị trên các đánh giá của bạn.
                  </small>
                </div>
                <div className="profile-phone-field">
                  <label>
                    Số điện thoại
                    <input
                      type="tel"
                      autoComplete="tel"
                      name="phone"
                      required={Boolean(user.phone)}
                      maxLength={24}
                      inputMode="tel"
                      value={form.phone}
                      disabled={phoneBusy}
                      onChange={(event) => change('phone', event.target.value)}
                      placeholder="Số điện thoại liên hệ"
                    />
                  </label>
                  <PhoneContact
                    phone={form.phone}
                    disabled={busy || loading}
                    onBusyChange={setPhoneBusy}
                    onSaved={(verified) => {
                      setForm((current) => ({ ...current, phone: verified.phone }));
                      setBaseline((current) => ({ ...current, phone: verified.phone }));
                      setSaved(false);
                    }}
                  />
                  <p className="phone-help">
                    Mỗi số điện thoại chỉ dùng cho một tài khoản. Lần đầu không cần mã. Để đổi số,
                    xác nhận bằng mã gửi qua email. Số đã lưu không thể xóa.
                  </p>
                </div>
                <div className="profile-field">
                  <label htmlFor="profile-email">Email đăng nhập</label>
                  <div className="profile-locked-field">
                    <input
                      id="profile-email"
                      type="email"
                      value={user.email}
                      readOnly
                      autoComplete="email"
                      aria-describedby="profile-email-note"
                    />
                    <LockKeyhole size={15} aria-hidden="true" />
                  </div>
                  <small id="profile-email-note">
                    Email dùng để đăng nhập và khôi phục mật khẩu.
                  </small>
                </div>
                <div className="profile-field">
                  <label htmlFor="profile-birthday">Ngày sinh</label>
                  <input
                    id="profile-birthday"
                    type="date"
                    name="date_of_birth"
                    autoComplete="bday"
                    min="1900-01-01"
                    max={vietnamToday()}
                    value={form.date_of_birth}
                    onChange={(event) => change('date_of_birth', event.target.value)}
                    aria-describedby="profile-birthday-note"
                  />
                  <small id="profile-birthday-note">Không bắt buộc.</small>
                </div>
              </div>
            </fieldset>
            <fieldset disabled={loading || busy}>
              <legend>
                <MapPin size={17} />
                Địa chỉ nhận hàng mặc định
              </legend>
              <p className="profile-field-note">Bạn vẫn có thể chọn địa chỉ khác khi đặt hàng.</p>
              <label>
                Địa chỉ nhận hàng
                <input
                  autoComplete="street-address"
                  name="address"
                  minLength={5}
                  maxLength={300}
                  value={form.address}
                  onChange={(event) => change('address', event.target.value)}
                  placeholder="Số nhà, đường, phường / xã"
                />
              </label>
              <label>
                Tỉnh / Thành phố
                <input
                  autoComplete="address-level1"
                  name="city"
                  minLength={2}
                  maxLength={100}
                  value={form.city}
                  onChange={(event) => change('city', event.target.value)}
                  placeholder="Tỉnh hoặc thành phố"
                />
              </label>
            </fieldset>
            {error && (
              <p className="form-error" role="alert">
                {error}
              </p>
            )}
            <div className="profile-form-footer">
              <span role="status">
                {loading ? (
                  'Đang tải thông tin…'
                ) : saved ? (
                  <>
                    <CheckCircle2 size={16} />
                    Đã lưu thông tin cá nhân
                  </>
                ) : phoneNeedsVerification ? (
                  'Nhập số mới và xác nhận qua email trước khi lưu.'
                ) : dirty ? (
                  'Bạn có thay đổi chưa lưu.'
                ) : (
                  'Thông tin chỉ hiển thị trong tài khoản của bạn.'
                )}
              </span>
              <Button
                type="submit"
                busy={busy}
                disabled={!dirty || loading || phoneBusy || phoneNeedsVerification}
              >
                <Check size={16} />
                Lưu thay đổi
              </Button>
            </div>
          </form>
        </section>
      </div>
    </main>
  );
}
