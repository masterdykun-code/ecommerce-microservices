const prefix = 'moc:';
export function load(key, fallback = null) {
  try {
    return JSON.parse(sessionStorage.getItem(prefix + key)) ?? fallback;
  } catch {
    return fallback;
  }
}
export function save(key, value) {
  try {
    if (value === null) sessionStorage.removeItem(prefix + key);
    else sessionStorage.setItem(prefix + key, JSON.stringify(value));
  } catch {
    /* Storage may be disabled; the current session still works. */
  }
}
