export function parseRetryAfter(value, now = Date.now()) {
  if (value === null || value === undefined || String(value).trim() === '') return null;
  const text = String(value).trim();
  if (/^\d+$/.test(text)) {
    const seconds = Number(text);
    return Number.isSafeInteger(seconds) ? Math.min(seconds, 86400) : null;
  }
  if (!text.endsWith('GMT')) return null;
  const date = Date.parse(text);
  return Number.isFinite(date)
    ? Math.min(86400, Math.max(0, Math.ceil((date - now) / 1000)))
    : null;
}
