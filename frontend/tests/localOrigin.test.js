import test from 'node:test';
import assert from 'node:assert/strict';
import { canonicalLocalUrl } from '../src/lib/localOrigin.js';

test('Docker Desktop loopback link opens the authorized localhost origin', () => {
  assert.equal(canonicalLocalUrl('http://127.0.0.1:8080/'), 'http://localhost:8080/');
});

test('canonical navigation keeps product filters, nested paths and fragments', () => {
  const source =
    'http://127.0.0.1:8080/san-pham?danh-muc=G%C3%B3c+l%C3%A0m+vi%E1%BB%87c&gia-tu=0#ket-qua-san-pham';
  assert.equal(canonicalLocalUrl(source), source.replace('127.0.0.1', 'localhost'));
  assert.equal(
    canonicalLocalUrl('http://127.0.0.1:8080/san-pham/42'),
    'http://localhost:8080/san-pham/42',
  );
});

test('localhost, cloud domains and other ports stay on their original origin', () => {
  for (const href of [
    'http://localhost:8080/',
    'https://mocdongian.duckdns.org/',
    'http://54.169.102.162:8080/',
    'http://127.0.0.1:5173/',
    'http://127.0.0.1:8081/',
    'https://127.0.0.1:8080/',
    'http://127.0.0.1.example.com:8080/',
  ])
    assert.equal(canonicalLocalUrl(href), null, href);
});
