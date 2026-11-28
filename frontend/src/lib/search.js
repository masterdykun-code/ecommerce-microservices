function normalizeText(value = '') {
  return value.toLocaleLowerCase('vi').normalize('NFC').trim().replace(/\s+/g, ' ');
}

export function normalizeSearch(value = '') {
  return normalizeText(value)
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd');
}

export function searchProductsByName(products, query) {
  const needle = normalizeText(query);
  if (!needle) return products;
  // Respect typed accents first: “sổ” should not suggest “sớm”.
  const exact = products.filter((product) => normalizeText(product.name).includes(needle));
  if (exact.length) return exact;
  const unaccented = normalizeSearch(needle);
  return products.filter((product) => normalizeSearch(product.name).includes(unaccented));
}
