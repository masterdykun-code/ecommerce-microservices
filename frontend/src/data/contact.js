import { normalizePhone } from '../lib/phone';

const phone = '0912508413';

export const CONTACT = {
  phone,
  phoneLabel: phone.replace(/(\d{4})(\d{3})(\d{3})/, '$1 $2 $3'),
  phoneHref: `tel:${normalizePhone(phone)}`,
  facebookUrl: 'https://www.facebook.com/nnduy.15022005',
  facebookLabel: 'nnduy.15022005',
};
