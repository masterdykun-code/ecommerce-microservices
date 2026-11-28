import { useEffect, useState } from 'react';
import { ArrowRight, Eye, EyeOff } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { Button, Dialog } from './UI';
import GoogleSignIn from './GoogleSignIn';
import { load, save } from '../lib/storage';

export default function AuthDialog() {
  const store = useStore();
  const [mode, setMode] = useState(store.session ? 'security' : 'login');
  const [email, setEmail] = useState(store.session?.user.email || ''),
    [password, setPassword] = useState(''),
    [code, setCode] = useState(''),
    [confirmation, setConfirmation] = useState('');
  const [visible, setVisible] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [message, setMessage] = useState('');
  const [resendAt, setResendAt] = useState(0),
    [resetToken, setResetToken] = useState(null);
  const [now, setNow] = useState(Date.now),
    [deliveryMode, setDeliveryMode] = useState('email');
  const purpose = ['forgot', 'resetCode', 'reset'].includes(mode) ? 'reset' : 'verify';
  const cooldownKey = (kind) => `email-code:${kind}:${email.trim().toLowerCase()}`;
  const resendSeconds = Math.max(0, Math.ceil((resendAt - now) / 1000));
  const waitLabel =
    resendSeconds >= 60 ? `${Math.ceil(resendSeconds / 60)} phút` : `${resendSeconds}s`;
  useEffect(() => {
    const saved = load(cooldownKey(purpose));
    setResendAt(Number(saved?.until) || 0);
    setDeliveryMode(saved?.mode === 'local' ? 'local' : 'email');
    setNow(Date.now());
  }, [email, purpose]);
  useEffect(() => {
    setNow(Date.now());
    if (!resendAt) return;
    const timer = setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= resendAt) clearInterval(timer);
    }, 1000);
    return () => clearInterval(timer);
  }, [resendAt]);
  function rememberCooldown(kind, seconds, delivery) {
    const until = Date.now() + Math.max(1, seconds) * 1000;
    const targetMode = delivery === 'local' ? 'local' : 'email';
    save(cooldownKey(kind), { until, mode: targetMode });
    setResendAt(until);
    setDeliveryMode(targetMode);
    setNow(Date.now());
  }
  const titles = {
    login: 'Chào bạn, ghé Mộc nhé.',
    register: 'Một góc nhỏ của riêng bạn.',
    verify: 'Xác thực email của bạn',
    forgot: 'Quên mật khẩu?',
    resetCode: 'Kiểm tra email của bạn',
    reset: 'Tạo mật khẩu mới',
    security: 'Bảo mật tài khoản',
  };
  function changeMode(next) {
    setMode(next);
    setError('');
    setMessage('');
    setCode('');
    setPassword('');
    setConfirmation('');
    setResetToken(null);
  }
  async function sendCode(kind) {
    const saved = load(cooldownKey(kind));
    if (saved?.until > Date.now()) {
      setResendAt(saved.until);
      setDeliveryMode(saved.mode === 'local' ? 'local' : 'email');
      setNow(Date.now());
      setMessage('Hãy dùng mã đã yêu cầu trước đó hoặc chờ hết thời gian để gửi lại.');
      return;
    }
    try {
      const result = await request(
        `/auth/${kind === 'verify' ? 'email' : 'password'}/request-code`,
        { method: 'POST', body: { email: email.trim() } },
      );
      setMessage(result.message);
      rememberCooldown(kind, result.retry_after ?? 60, result.delivery_mode);
    } catch (failure) {
      if (failure.status === 429 || (failure.status === 503 && failure.retryAfter !== null)) {
        rememberCooldown(kind, failure.retryAfter ?? 60, failure.deliveryMode);
      }
      throw failure;
    }
  }
  async function submit(event) {
    event.preventDefault();
    setError('');
    setMessage('');
    if (mode === 'reset' && !resetToken) {
      setMode('forgot');
      setError('Vui lòng yêu cầu và xác nhận mã trước.');
      return;
    }
    if (mode === 'reset' && password !== confirmation) {
      setError('Hai mật khẩu chưa khớp. Bạn kiểm tra lại nhé.');
      return;
    }
    setBusy(true);
    try {
      const credentials = { email: email.trim(), password };
      if (mode === 'forgot') {
        await sendCode('reset');
        setMode('resetCode');
        setCode('');
        return;
      }
      if (mode === 'resetCode') {
        const proof = await request('/auth/password/verify-code', {
          method: 'POST',
          body: { email: email.trim(), code },
        });
        setResetToken(proof.reset_token);
        setMode('reset');
        setPassword('');
        setConfirmation('');
        setCode('');
        setMessage('Mã đã được xác thực. Hãy chọn mật khẩu mới.');
        return;
      }
      if (mode === 'reset') {
        const result = await request('/auth/password/reset', {
          method: 'POST',
          body: { ...credentials, reset_token: resetToken },
        });
        if (store.session) await store.signOut(false);
        setMode('login');
        setPassword('');
        setCode('');
        setResetToken(null);
        setConfirmation('');
        setMessage(result.message);
        return;
      }
      if (mode === 'verify') {
        await request('/auth/email/verify', {
          method: 'POST',
          body: { email: email.trim(), code },
        });
        if (!password) {
          setMode('login');
          setMessage('Email đã được xác thực. Bạn đăng nhập nhé.');
          return;
        }
      }
      if (mode === 'register')
        await request('/auth/register', { method: 'POST', body: credentials });
      const result = await request('/auth/login', { method: 'POST', body: credentials });
      await store.authenticated(result.access_token);
      store.notify(
        mode === 'register' || mode === 'verify'
          ? 'Chào mừng bạn ghé Mộc.'
          : 'Rất vui được gặp lại bạn.',
      );
    } catch (failure) {
      if (failure.message === 'EMAIL_NOT_VERIFIED') {
        setMode('verify');
        try {
          await sendCode('verify');
        } catch (deliveryError) {
          setError(errorText(deliveryError));
        }
      } else setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  async function google(credential) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      if (mode === 'security') {
        await request('/auth/google/link', {
          method: 'POST',
          token: store.session.token,
          body: { credential },
        });
        setMessage('Đã liên kết Google. Lần sau bạn có thể đăng nhập bằng Google.');
      } else {
        const result = await request('/auth/google', { method: 'POST', body: { credential } });
        await store.authenticated(result.access_token);
        store.notify('Đăng nhập Google thành công.');
      }
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  async function resend() {
    if (busy) return;
    if (Date.now() < resendAt) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await sendCode(mode === 'verify' ? 'verify' : 'reset');
      setCode('');
      setResetToken(null);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog title={titles[mode]} onClose={() => store.setAuthOpen(false)} className="auth-dialog">
      <p className="dialog-description">
        {mode === 'security'
          ? email
          : mode === 'verify' || mode === 'resetCode'
            ? 'Nhập mã xác nhận gồm 6 chữ số. Mã có hiệu lực 10 phút.'
            : mode === 'reset'
              ? 'Tạo mật khẩu mới để bảo vệ tài khoản của bạn.'
              : mode === 'forgot'
                ? 'Nhập email bạn đã dùng để đăng ký tài khoản Mộc.'
                : store.authMessage ||
                  'Lưu giỏ hàng, theo dõi đơn và chia sẻ về món đồ bạn yêu thích.'}
      </p>
      {['verify', 'resetCode'].includes(mode) &&
        (deliveryMode === 'local' ? (
          <div className="auth-local-mail">
            <b>Email thử nghiệm</b>
            <p>Mã được lưu trong hộp thư thử nghiệm của cửa hàng.</p>
            <a href="http://127.0.0.1:8025" target="_blank" rel="noopener noreferrer">
              Mở hộp thư nhận mã<span className="sr-only"> (mở trong tab mới)</span>
            </a>
          </div>
        ) : (
          <p className="auth-mail-hint">Kiểm tra Hộp thư đến và Thư rác (Spam) của email này.</p>
        ))}
      {['login', 'register'].includes(mode) && (
        <div className="auth-tabs">
          <button
            className={mode === 'login' ? 'active' : ''}
            disabled={busy}
            onClick={() => changeMode('login')}
          >
            Đăng nhập
          </button>
          <button
            className={mode === 'register' ? 'active' : ''}
            disabled={busy}
            onClick={() => changeMode('register')}
          >
            Tạo tài khoản
          </button>
        </div>
      )}
      {mode === 'security' ? (
        <div className="form-stack">
          <Button variant="outline" onClick={() => changeMode('forgot')}>
            Đổi mật khẩu bằng mã email
          </Button>
          <Button
            variant="outline"
            busy={busy}
            onClick={async () => {
              setBusy(true);
              setError('');
              try {
                await request('/auth/logout-all', { method: 'POST', token: store.session.token });
                await store.signOut(false);
                store.setAuthOpen(false);
                store.notify('Đã đăng xuất tất cả phiên.');
              } catch (failure) {
                setError(errorText(failure));
              } finally {
                setBusy(false);
              }
            }}
          >
            Đăng xuất tất cả thiết bị
          </Button>
          <p className="muted">Liên kết tài khoản Google có cùng địa chỉ email:</p>
          <GoogleSignIn onCredential={google} disabled={busy} />
        </div>
      ) : (
        <form onSubmit={submit} className="form-stack">
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              disabled={busy}
              required
              maxLength={320}
              value={email}
              readOnly={['verify', 'resetCode', 'reset'].includes(mode)}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="ban@example.com"
            />
          </label>
          {['verify', 'resetCode'].includes(mode) && (
            <label>
              Mã xác nhận
              <input
                name="code"
                disabled={busy}
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                minLength={6}
                maxLength={6}
                required
                value={code}
                onChange={(event) => setCode(event.target.value.replace(/[^0-9]/g, ''))}
                placeholder="6 chữ số"
              />
            </label>
          )}
          {['login', 'register', 'reset'].includes(mode) && (
            <label>
              {mode === 'reset' ? 'Mật khẩu mới' : 'Mật khẩu'}
              <div className="password-input">
                <input
                  type={visible ? 'text' : 'password'}
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  disabled={busy}
                  required
                  minLength={mode === 'login' ? 1 : 12}
                  maxLength={128}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === 'login' ? 'Mật khẩu của bạn' : 'Ít nhất 12 ký tự'}
                />
                <button
                  type="button"
                  onClick={() => setVisible(!visible)}
                  aria-label={visible ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                >
                  {visible ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </label>
          )}
          {mode === 'reset' && (
            <label>
              Nhập lại mật khẩu mới
              <input
                type={visible ? 'text' : 'password'}
                autoComplete="new-password"
                required
                minLength={12}
                maxLength={128}
                value={confirmation}
                onChange={(event) => setConfirmation(event.target.value)}
                disabled={busy}
              />
            </label>
          )}
          <Button type="submit" busy={busy} className="full-width">
            {
              {
                login: 'Đăng nhập',
                register: 'Tạo tài khoản',
                verify: 'Xác thực email',
                forgot: 'Gửi mã xác nhận',
                resetCode: 'Xác nhận mã',
                reset: 'Lưu mật khẩu mới',
              }[mode]
            }
            <ArrowRight size={17} />
          </Button>
          {mode === 'login' && (
            <button
              className="text-link"
              type="button"
              disabled={busy}
              onClick={() => changeMode('forgot')}
            >
              Quên mật khẩu?
            </button>
          )}
          {['verify', 'resetCode'].includes(mode) && (
            <button
              className="text-link"
              type="button"
              disabled={busy || resendSeconds > 0}
              onClick={resend}
            >
              {resendSeconds > 0 ? `Gửi lại sau ${waitLabel}` : 'Gửi lại mã xác nhận'}
            </button>
          )}
          {mode === 'reset' && (
            <button
              type="button"
              className="text-link"
              disabled={busy}
              onClick={() => changeMode('forgot')}
            >
              Yêu cầu mã mới
            </button>
          )}
          {!['login', 'register'].includes(mode) && (
            <button
              type="button"
              className="cart-continue"
              disabled={busy}
              onClick={() => changeMode('login')}
            >
              Trở lại đăng nhập
            </button>
          )}
        </form>
      )}
      {message && (
        <p className="auth-message" role="status">
          {message}
        </p>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {['login', 'register'].includes(mode) && (
        <GoogleSignIn onCredential={google} disabled={busy} />
      )}
    </Dialog>
  );
}
