export function normalizePhone(value = '') {
  let phone = String(value || '')
    .trim()
    .replace(/[\s().-]/g, '');
  if (phone.startsWith('00')) phone = '+' + phone.slice(2);
  if (/^0[0-9]{9}$/.test(phone)) phone = '+84' + phone.slice(1);
  return /^\+[1-9][0-9]{8,14}$/.test(phone) ? phone : '';
}
export function hasAccountPhone(user, phone) {
  const canonical = normalizePhone(phone);
  return Boolean(canonical && user?.phone && normalizePhone(user.phone) === canonical);
}
