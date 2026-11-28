// Use the Google-authorized local host when opening the Docker Desktop port link.
// Only the public local storefront entry is normalized; API requests are unchanged.
export function canonicalLocalUrl(href) {
  const url = new URL(href);
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || url.port !== '8080') return null;
  url.hostname = 'localhost';
  return url.href;
}
