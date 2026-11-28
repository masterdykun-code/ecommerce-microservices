import { useEffect, useRef, useState } from 'react';
import { request } from '../lib/api';

let sdk;
function loadSdk() {
  if (window.google?.accounts?.id) return Promise.resolve();
  if (!sdk)
    sdk = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://accounts.google.com/gsi/client';
      script.async = true;
      script.onload = resolve;
      script.onerror = () => {
        sdk = null;
        script.remove();
        reject(new Error('Google unavailable'));
      };
      document.head.appendChild(script);
    });
  return sdk;
}
export default function GoogleSignIn({ onCredential, disabled = false }) {
  const container = useRef(null),
    callback = useRef(onCredential);
  callback.current = onCredential;
  const [error, setError] = useState(''),
    [enabled, setEnabled] = useState(false);
  useEffect(() => {
    let cancelled = false;
    request('/auth/google/config')
      .then(async (config) => {
        if (!config.client_id || cancelled) return;
        setEnabled(true);
        await loadSdk();
        if (cancelled) return;
        window.google.accounts.id.initialize({
          client_id: config.client_id,
          nonce: config.nonce,
          auto_select: false,
          callback: (result) => {
            if (!cancelled) callback.current(result.credential);
          },
        });
        window.google.accounts.id.renderButton(container.current, {
          type: 'standard',
          theme: 'outline',
          size: 'large',
          text: 'continue_with',
          locale: 'vi',
          width: 300,
        });
      })
      .catch(() => {
        if (!cancelled) setError('Chưa tải được đăng nhập Google. Bạn có thể dùng email.');
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return (
    <>
      {enabled && (
        <div className="auth-divider">
          <span>hoặc dùng Google</span>
        </div>
      )}
      <div className="google-signin" ref={container} inert={disabled ? true : undefined} />
      {error && <p className="muted">{error}</p>}
    </>
  );
}
