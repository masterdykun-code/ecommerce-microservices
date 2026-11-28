export function vietnamToday(now = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Ho_Chi_Minh',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(now);
  const get = (type) => parts.find((part) => part.type === type).value;
  return get('year') + '-' + get('month') + '-' + get('day');
}
export function reportRange(period, now = new Date()) {
  const end = vietnamToday(now);
  const start = new Date(end + 'T00:00:00Z');
  if (period === 'year') {
    start.setUTCFullYear(start.getUTCFullYear() - 4);
    start.setUTCMonth(0, 1);
  } else if (period === 'month') {
    start.setUTCDate(1);
    start.setUTCMonth(start.getUTCMonth() - 11);
  } else if (period === 'week') {
    start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7) - 77);
  } else start.setUTCDate(start.getUTCDate() - 29);
  return { start_date: start.toISOString().slice(0, 10), end_date: end };
}
export function vietnamInput(value = new Date().toISOString()) {
  return new Date(Date.parse(value) + 7 * 3600000).toISOString().slice(0, 16);
}
export function fromVietnamInput(value) {
  return new Date(value + ':00+07:00').toISOString();
}
export function periodLabel(value, period = 'day') {
  const [year, month, day] = value.split('-');
  if (period === 'year') return year;
  if (period === 'month') return month + '/' + year;
  return (period === 'week' ? 'Tuần ' : '') + day + '/' + month + '/' + year;
}
