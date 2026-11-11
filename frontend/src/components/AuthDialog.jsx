import { useState } from 'react';
import { ArrowRight, Eye, EyeOff } from 'lucide-react';
import { useStore } from '../Store';
import { request, errorText } from '../lib/api';
import { Button, Dialog } from './UI';

export default function AuthDialog() {
  const store = useStore();
  const [mode, setMode] = useState('login'), [email, setEmail] = useState(''), [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault(); setError(''); setBusy(true);
    try {
      const credentials = { email: email.trim(), password };
      if (mode === 'register') await request('/auth/register', { method: 'POST', body: credentials });
      const result = await request('/auth/login', { method: 'POST', body: credentials });
      await store.authenticated(result.access_token);
      store.notify(mode === 'register' ? 'Chào mừng bạn ghé Mộc.' : 'Rất vui được gặp lại bạn.');
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }
  return <Dialog title={mode === 'login' ? 'Chào bạn, ghé Mộc nhé.' : 'Một góc nhỏ của riêng bạn.'} onClose={() => store.setAuthOpen(false)} className="auth-dialog">
    <p className="dialog-description">{store.authMessage || 'Lưu giỏ hàng, theo dõi đơn và kể Mộc nghe về món đồ bạn yêu thích.'}</p>
    <div className="auth-tabs"><button className={mode === 'login' ? 'active' : ''} onClick={() => { setMode('login'); setError(''); }}>Đăng nhập</button><button className={mode === 'register' ? 'active' : ''} onClick={() => { setMode('register'); setError(''); }}>Tạo tài khoản</button></div>
    <form onSubmit={submit} className="form-stack"><label>Email<input type="email" autoComplete="email" required maxLength={320} value={email} onChange={e => setEmail(e.target.value)} placeholder="ban@example.com"/></label>
      <label>Mật khẩu<div className="password-input"><input type={visible ? 'text' : 'password'} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required minLength={mode === 'register' ? 12 : 1} maxLength={128} value={password} onChange={e => setPassword(e.target.value)} placeholder={mode === 'register' ? 'Ít nhất 12 ký tự' : 'Mật khẩu của bạn'}/><button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}>{visible ? <EyeOff size={17}/> : <Eye size={17}/>}</button></div></label>
      {error && <p className="form-error" role="alert">{error}</p>}<Button type="submit" busy={busy} className="full-width">{mode === 'login' ? 'Đăng nhập' : 'Tạo tài khoản'}<ArrowRight size={17}/></Button>
      <p className="form-footnote">{mode === 'register' ? 'Một email, một tài khoản. Bạn có thể bắt đầu với món đồ đầu tiên.' : 'Chưa có tài khoản?'} {mode === 'login' && <button type="button" onClick={() => { setMode('register'); setError(''); }}>Ghé cùng Mộc ngay</button>}</p>
    </form>
  </Dialog>;
}
