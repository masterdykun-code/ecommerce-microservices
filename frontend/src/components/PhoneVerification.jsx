import { useEffect, useId, useRef, useState } from 'react';
import { CheckCircle2, MessageSquare, ShieldCheck } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { hasVerifiedPhone, normalizePhone } from '../lib/phone';
import { Button } from './UI';

export default function PhoneVerification({ phone, onVerified, onBusyChange, disabled = false }) {
  const store = useStore(), canonical = normalizePhone(phone), currentPhone = useRef(canonical), inputId = useId();
  currentPhone.current = canonical;
  const [challenge, setChallenge] = useState(null), [code, setCode] = useState(''), [testMessage, setTestMessage] = useState(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [message, setMessage] = useState(''), [retryAt, setRetryAt] = useState(0), [seconds, setSeconds] = useState(0);
  const verified = hasVerifiedPhone(store.session?.user, phone);
  useEffect(() => { setChallenge(null); setCode(''); setTestMessage(null); setError(''); setMessage(''); }, [canonical]);
  useEffect(() => {
    if (!retryAt) return;
    const tick = () => setSeconds(Math.max(0, Math.ceil((retryAt - Date.now()) / 1000)));
    tick(); const timer = setInterval(tick, 1000); return () => clearInterval(timer);
  }, [retryAt]);
  function working(value) { setBusy(value); onBusyChange?.(value); }
  async function send() {
    if (!canonical || busy) return;
    const target = canonical; working(true); setError(''); setTestMessage(null); setCode('');
    try {
      const result = await request('/auth/phone/request-code', { method: 'POST', token: store.session.token, body: { phone: target } });
      if (currentPhone.current !== target) return;
      setChallenge(result); setMessage(result.message); setRetryAt(Date.now() + result.retry_after * 1000);
    } catch (failure) { setError(errorText(failure)); if (failure.status === 401) store.report(failure); }
    finally { working(false); }
  }
  async function inbox() {
    working(true); setError('');
    try {
      const result = await request('/auth/phone/test-message', { token: store.session.token });
      if (result.challenge_id !== challenge.challenge_id || normalizePhone(result.phone) !== currentPhone.current) throw new Error('Tin nhắn đã thay đổi. Vui lòng gửi lại mã.');
      setTestMessage(result);
    } catch (failure) { setError(errorText(failure)); }
    finally { working(false); }
  }
  async function verify() {
    if (!/^[0-9]{6}$/.test(code)) { setError('Nhập đủ 6 chữ số trong mã xác nhận.'); return; }
    working(true); setError('');
    try {
      const user = await request('/auth/phone/verify', { method: 'POST', token: store.session.token, body: { phone: canonical, challenge_id: challenge.challenge_id, code } });
      store.updateUser(user); setChallenge(null); setTestMessage(null); setCode(''); setMessage(''); onVerified?.(user);
    } catch (failure) { setError(errorText(failure)); if (failure.status === 401) store.report(failure); }
    finally { working(false); }
  }
  if (!phone?.trim()) return null;
  if (verified) return <p className="phone-verified" role="status"><ShieldCheck size={14}/>Đã xác nhận số điện thoại{store.session.user.phone_verification_method === 'local' && <small>Thử nghiệm</small>}</p>;
  return <div className="phone-verification"><div className="phone-verification-heading"><span><MessageSquare size={14}/>Xác nhận số điện thoại</span><Button type="button" variant="outline" busy={busy && !challenge} disabled={disabled || busy || !canonical || seconds > 0} onClick={send}>{seconds > 0 ? `Gửi lại sau ${seconds}s` : challenge ? 'Gửi lại mã SMS' : 'Gửi mã SMS'}</Button></div>
    {!canonical && <p className="phone-help">Nhập số Việt Nam dạng 09… hoặc số có mã quốc gia như +84…</p>}
    {message && <p className="phone-help" role="status">{message}</p>}
    {challenge && <><div className="phone-code-row"><label htmlFor={inputId}>Mã xác nhận điện thoại<input id={inputId} inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} disabled={busy || disabled} onChange={event => setCode(event.target.value.replace(/[^0-9]/g, ''))} placeholder="6 chữ số"/></label><Button type="button" busy={busy} disabled={disabled || code.length !== 6} onClick={verify}><CheckCircle2 size={15}/>Xác nhận số điện thoại</Button></div>
      {challenge.delivery_mode === 'local' && <div className="sms-local-inbox"><button type="button" className="text-link" disabled={busy || disabled} onClick={inbox}>Xem tin nhắn SMS thử nghiệm</button>{testMessage && <div className="sms-local-message"><small>Tin nhắn thử nghiệm gửi đến {testMessage.phone}</small><p>Mã xác nhận: <strong>{testMessage.code}</strong></p><small>Chỉ dùng để kiểm thử tại máy, chưa gửi đến điện thoại thật.</small></div>}</div>}
    </>}
    {error && <p className="form-error" role="alert">{error}</p>}
  </div>;
}
