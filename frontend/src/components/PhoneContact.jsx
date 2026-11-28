import { useEffect, useId, useRef, useState } from 'react';
import { CheckCircle2, Mail, Check } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { hasAccountPhone, normalizePhone } from '../lib/phone';
import { Button } from './UI';

export default function PhoneContact({ phone, onSaved, onBusyChange, disabled = false }) {
  const store = useStore(),
    canonical = normalizePhone(phone),
    currentPhone = useRef(canonical),
    inputId = useId();
  currentPhone.current = canonical;
  const [challenge, setChallenge] = useState(null),
    [code, setCode] = useState('');
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [message, setMessage] = useState(''),
    [retryAt, setRetryAt] = useState(0),
    [seconds, setSeconds] = useState(0);
  const saved = hasAccountPhone(store.session?.user, phone);
  useEffect(() => {
    setChallenge(null);
    setCode('');
    setError('');
    setMessage('');
  }, [canonical]);
  useEffect(() => {
    if (!retryAt) return;
    const tick = () => setSeconds(Math.max(0, Math.ceil((retryAt - Date.now()) / 1000)));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [retryAt]);
  function working(value) {
    setBusy(value);
    onBusyChange?.(value);
  }
  async function send() {
    if (!canonical || busy) return;
    const target = canonical;
    working(true);
    setError('');
    setCode('');
    try {
      const result = await request('/auth/phone/change/request-code', {
        method: 'POST',
        token: store.session.token,
        body: { phone: target },
      });
      if (currentPhone.current !== target) return;
      setChallenge(result);
      setMessage(result.message);
      setRetryAt(Date.now() + result.retry_after * 1000);
    } catch (failure) {
      setError(errorText(failure));
      if (failure.status === 401) store.report(failure);
    } finally {
      working(false);
    }
  }
  async function verify() {
    if (!/^[0-9]{6}$/.test(code)) {
      setError('Nhập đủ 6 chữ số trong mã xác nhận.');
      return;
    }
    const token = store.session.token;
    working(true);
    setError('');
    try {
      const user = await request('/auth/phone/change/confirm', {
        method: 'POST',
        token,
        body: { phone: canonical, challenge_id: challenge.challenge_id, code },
      });
      store.updateUser(user, token);
      setChallenge(null);
      setCode('');
      setMessage('');
      onSaved?.(user);
    } catch (failure) {
      setError(errorText(failure));
      if (failure.status === 401) store.report(failure);
    } finally {
      working(false);
    }
  }
  const previous = store.session?.user?.phone;
  if (!phone?.trim())
    return previous ? (
      <p className="form-error" role="alert">
        Không thể xóa số đã lưu. Hãy nhập số mới để thay đổi qua email.
      </p>
    ) : null;
  if (!previous)
    return (
      <p className="phone-help">
        Số đầu tiên được lưu khi bạn lưu hồ sơ hoặc đặt hàng, không cần mã xác nhận.
      </p>
    );
  if (saved)
    return (
      <p className="phone-saved" role="status">
        <Check size={14} />
        Số điện thoại đã lưu
      </p>
    );
  return (
    <div className="phone-change">
      <div className="phone-change-heading">
        <span>
          <Mail size={14} />
          Xác nhận đổi số qua email
        </span>
        <Button
          type="button"
          variant="outline"
          busy={busy && !challenge}
          disabled={disabled || busy || !canonical || seconds > 0}
          onClick={send}
        >
          {seconds > 0
            ? `Gửi lại sau ${seconds}s`
            : challenge
              ? 'Gửi lại mã email'
              : 'Gửi mã qua email'}
        </Button>
      </div>
      <p className="phone-help">
        Mã được gửi đến {store.session?.user?.email}. Số hiện tại được giữ đến khi xác nhận thành
        công.
      </p>
      {!canonical && (
        <p className="phone-help">Nhập số Việt Nam dạng 09… hoặc số có mã quốc gia như +84…</p>
      )}
      {message && (
        <p className="phone-help" role="status">
          {message}
        </p>
      )}
      {challenge && (
        <div className="phone-code-row">
          <label htmlFor={inputId}>
            Mã xác nhận từ email
            <input
              id={inputId}
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={code}
              disabled={busy || disabled}
              onChange={(event) => setCode(event.target.value.replace(/[^0-9]/g, ''))}
              placeholder="6 chữ số"
            />
          </label>
          <Button
            type="button"
            busy={busy}
            disabled={disabled || code.length !== 6}
            onClick={verify}
          >
            <CheckCircle2 size={15} />
            Xác nhận đổi số
          </Button>
        </div>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
