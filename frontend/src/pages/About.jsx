import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Copy, MessageCircle, Phone } from 'lucide-react';
import { CONTACT } from '../data/contact';
import '../about.css';

function usePageMeta(title, description) {
  useEffect(() => {
    const previousTitle = document.title;
    const meta = document.querySelector('meta[name="description"]');
    const previousDescription = meta?.content;
    document.title = title;
    if (meta) meta.content = description;
    return () => {
      document.title = previousTitle;
      if (meta) meta.content = previousDescription;
    };
  }, [title, description]);
}

function Breadcrumb({ current }) {
  return (
    <nav className="about-breadcrumb" aria-label="Đường dẫn trang">
      <Link to="/">Trang chủ</Link>
      <span aria-hidden="true">/</span>
      <span aria-current="page">{current}</span>
    </nav>
  );
}

function ContactSection({ standalone = false }) {
  const [copyStatus, setCopyStatus] = useState('');
  const Heading = standalone ? 'h1' : 'h2';
  async function copyPhone() {
    try {
      await navigator.clipboard.writeText(CONTACT.phone);
      setCopyStatus('Đã sao chép số điện thoại.');
    } catch {
      setCopyStatus('Bạn có thể chọn số điện thoại bên trên để sao chép.');
    }
  }
  return (
    <section
      className={`moc-contact${standalone ? ' moc-contact-standalone' : ''}`}
      id="lien-he"
      aria-labelledby="contact-heading"
    >
      <div className="moc-contact-intro">
        <p className="about-eyebrow">GIỮ LIÊN LẠC</p>
        <Heading id="contact-heading">
          {standalone ? (
            <>
              Liên hệ
              <br />
              với Mộc.
            </>
          ) : (
            <>
              Mình trò chuyện
              <br />
              <em>một chút nhé.</em>
            </>
          )}
        </Heading>
        <p>
          Bạn muốn hỏi thêm về một món đồ, cần hỗ trợ đơn hàng hay có điều muốn góp ý? Mộc ở đây để
          lắng nghe.
        </p>
        <p className="moc-contact-note">
          Nếu cần hỗ trợ đơn hàng, bạn nhớ gửi kèm mã đơn để chúng mình kiểm tra nhanh hơn nhé.
        </p>
      </div>
      <div className="moc-contact-details">
        <div className="moc-contact-row">
          <span className="moc-contact-icon">
            <Phone size={22} strokeWidth={1.5} aria-hidden="true" />
          </span>
          <div className="moc-contact-channel">
            <h3>Gọi cho Mộc</h3>
            <a
              className="moc-phone-link"
              href={CONTACT.phoneHref}
              aria-label={`Gọi ${CONTACT.phone}`}
            >
              {CONTACT.phoneLabel}
            </a>
            <p>Chạm vào số để mở cuộc gọi trên điện thoại.</p>
            <button className="moc-copy-phone" type="button" onClick={copyPhone}>
              {copyStatus.startsWith('Đã') ? (
                <Check size={15} aria-hidden="true" />
              ) : (
                <Copy size={15} aria-hidden="true" />
              )}
              Sao chép số điện thoại
            </button>
            <span className="moc-copy-status" role="status" aria-live="polite">
              {copyStatus}
            </span>
          </div>
        </div>
        <div className="moc-contact-row">
          <span className="moc-contact-icon">
            <MessageCircle size={22} strokeWidth={1.5} aria-hidden="true" />
          </span>
          <div className="moc-contact-channel">
            <h3>Kết nối qua Facebook</h3>
            <a
              className="moc-facebook-link"
              href={CONTACT.facebookUrl}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Mở Facebook của Mộc trong tab mới"
            >
              {CONTACT.facebookLabel}
            </a>
            <p>Gửi tin nhắn hoặc để lại lời nhắn cho Mộc.</p>
            <a
              className="moc-contact-action"
              href={CONTACT.facebookUrl}
              target="_blank"
              rel="noopener noreferrer"
            >
              Ghé Facebook<span className="sr-only"> (mở trong tab mới)</span>
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}

export default function About() {
  usePageMeta(
    'Về Mộc — Đồ dùng cho ngày thường',
    'Câu chuyện của Mộc và những món đồ giản dị cho ngày thường. Liên hệ 0912508413 hoặc kết nối qua Facebook.',
  );
  return (
    <main className="about-page shell">
      <Breadcrumb current="Về Mộc" />
      <section className="about-hero" aria-labelledby="about-title">
        <div className="about-hero-copy">
          <p className="about-eyebrow">CHUYỆN CỦA MỘC</p>
          <h1 id="about-title">
            Đồ dùng giản dị.
            <br />
            <em>
              Ngày thường
              <br className="about-title-break" /> dễ chịu.
            </em>
          </h1>
          <p>
            Một chiếc cốc quen tay. Một góc bàn đủ gọn. Những món đồ nhỏ, có chỗ trong cuộc sống của
            bạn.
          </p>
          <div className="about-hero-actions">
            <Link className="button button-primary" to="/san-pham">
              Khám phá cửa hàng
            </Link>
            <a className="about-inline-link" href="#lien-he">
              Liên hệ với Mộc
            </a>
          </div>
          <span className="about-signature">
            mộc<span>.</span>
          </span>
        </div>
        <figure className="about-hero-photo">
          <img
            src="/images/story.jpg"
            alt="Bình gốm trắng và những nhành hoa trên góc bàn gỗ ngập nắng"
            width="960"
            height="1100"
            fetchPriority="high"
          />
          <figcaption>Ít hơn một chút. Vừa đủ cho mình.</figcaption>
        </figure>
      </section>
      <section className="about-story" aria-labelledby="about-story-title">
        <div>
          <p className="about-eyebrow">MỘT CHÚT VỀ CHÚNG MÌNH</p>
          <h2 id="about-story-title">
            Từ những
            <br />
            <em>điều nhỏ.</em>
          </h2>
        </div>
        <div className="about-story-copy">
          <p>
            Ở Mộc, chúng mình dành chỗ cho những món đồ quen thuộc: chiếc cốc cho buổi sáng, ngọn
            đèn bên bàn làm việc, một chút hương nhẹ khi trở về nhà.
          </p>
          <p>
            Không cần thay đổi cả căn phòng. Đôi khi, chỉ cần một món đồ vừa tay, dễ dùng và hợp với
            góc nhỏ của bạn. Mộc muốn cùng bạn bắt đầu từ những lựa chọn như thế.
          </p>
        </div>
      </section>
      <section className="about-values" aria-labelledby="about-values-title">
        <div className="about-values-heading">
          <p className="about-eyebrow">CÁCH MỘC CHỌN</p>
          <h2 id="about-values-title">
            Để mỗi món đồ
            <br />
            được dùng và được yêu.
          </h2>
        </div>
        <div className="about-value-list">
          <article>
            <h3>Dùng được mỗi ngày</h3>
            <p>Những món đồ dễ dùng, có ích trong nhịp sống quen thuộc của bạn.</p>
          </article>
          <article>
            <h3>Vừa vặn với góc nhà</h3>
            <p>Màu sắc nhẹ nhàng, hình dáng gọn gàng, dễ đặt cạnh những thứ bạn đã có.</p>
          </article>
          <article>
            <h3>Chọn điều mình thật sự cần</h3>
            <p>Mua vì phù hợp với mình. Giữ lại vì vẫn muốn dùng vào ngày mai.</p>
          </article>
        </div>
      </section>
      <ContactSection />
      <div className="about-closing">
        <p>Cảm ơn bạn đã ghé Mộc.</p>
        <Link className="about-inline-link" to="/san-pham">
          Tìm một món đồ cho mình
        </Link>
      </div>
    </main>
  );
}

export function Contact() {
  usePageMeta(
    'Liên hệ — Mộc',
    'Liên hệ Mộc qua số điện thoại 0912508413 hoặc Facebook nnduy.15022005 để hỏi về sản phẩm, đơn hàng và gửi góp ý.',
  );
  return (
    <main className="about-page contact-page shell">
      <Breadcrumb current="Liên hệ" />
      <ContactSection standalone />
      <section className="contact-shop-note" aria-labelledby="contact-shop-title">
        <img
          src="/images/home.jpg"
          alt="Góc phòng với bàn gỗ, ghế tựa và cây xanh"
          width="480"
          height="320"
          loading="lazy"
        />
        <div>
          <p className="about-eyebrow">TRONG LÚC CHỜ MỘC</p>
          <h2 id="contact-shop-title">
            Ghé cửa hàng
            <br />
            <em>một chút nhé.</em>
          </h2>
          <Link className="about-inline-link" to="/san-pham">
            Xem các món đồ
          </Link>
        </div>
        <Link className="contact-order-link" to="/don-hang">
          Xem đơn hàng của bạn
        </Link>
      </section>
    </main>
  );
}
