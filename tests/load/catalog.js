import http from 'k6/http';
import { check, sleep } from 'k6';

const seconds = Number(__ENV.STAGE_SECONDS || 15);
export const options = {
  stages: [
    { duration: `${seconds}s`, target: 10 },
    { duration: `${seconds}s`, target: 30 },
    { duration: `${seconds}s`, target: 50 },
    { duration: '5s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1000'],
    checks: ['rate>0.99'],
  },
};

export default function () {
  const response = http.get(`${__ENV.BASE_URL || 'http://gateway'}/products?limit=8`, {
    headers: { 'X-Request-ID': `load-${__VU}-${__ITER}` },
    tags: { name: 'GET /products', service: 'product' },
  });
  let products;
  try { products = response.json(); } catch (_) { products = null; }
  check(response, {
    'HTTP 200': r => r.status === 200,
    'nonempty product list': () => Array.isArray(products) && products.length > 0,
    'valid prices and stock': () => Array.isArray(products) && products.every(p =>
      Number(p.price) > 0 && Number.isInteger(p.stock) && p.stock >= 0),
    'request correlation': r => Boolean(r.headers['X-Request-Id'] || r.headers['X-Request-ID']),
  });
  sleep(0.1);
}
