import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ImagePlus, X } from 'lucide-react';
import { Dialog } from './UI';
import { useStore } from '../Store';
import './photos.css';

const maxPhotos = 3;

// Existing review photos are IDs. Only new File objects need to be uploaded.
export function withPhotos(path, payload, photos) {
  const files = photos.filter((photo) => photo instanceof File);
  if (!files.length) return { path, body: payload };
  const body = new FormData();
  body.append('payload', JSON.stringify(payload));
  for (const file of files) body.append('images', file);
  return { path: path + '/with-images', body };
}

function Photo({ source, token, label, onZoom }) {
  const [url, setUrl] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let objectUrl;
    const controller = new AbortController();
    setFailed(false);
    setUrl(null);
    function show(blob) {
      if (controller.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }
    if (source instanceof File) show(source);
    else if (!token) setUrl(source);
    else {
      fetch(source, {
        headers: { Authorization: 'Bearer ' + token },
        signal: controller.signal,
        redirect: 'error',
      })
        .then((response) => {
          if (!response.ok || !response.headers.get('content-type')?.startsWith('image/'))
            throw new Error('Image unavailable');
          return response.blob();
        })
        .then(show)
        .catch(() => {
          if (!controller.signal.aborted) setFailed(true);
        });
    }
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [source, token]);

  return (
    <button
      type="button"
      className="photo-tile"
      disabled={!url || failed}
      onClick={() => onZoom({ url, label })}
      aria-label={'Xem ' + label.toLowerCase()}
    >
      {failed ? (
        'Lỗi tải ảnh'
      ) : url ? (
        <img src={url} alt={label} loading="lazy" onError={() => setFailed(true)} />
      ) : (
        'Đang tải…'
      )}
    </button>
  );
}

function PhotoStrip({ photos, path, token, label, onRemove, children }) {
  const [zoom, setZoom] = useState(null);
  return (
    <div className="photo-strip">
      {photos.map((photo, index) => (
        <div className="photo-slot" key={typeof photo === 'string' ? photo : index}>
          <Photo
            source={typeof photo === 'string' ? path + photo : photo}
            label={label + ' ' + (index + 1)}
            token={token}
            onZoom={setZoom}
          />
          {onRemove && (
            <button
              type="button"
              className="photo-remove"
              aria-label={'Gỡ ảnh ' + (index + 1)}
              onClick={() => onRemove(index)}
            >
              <X size={15} />
            </button>
          )}
        </div>
      ))}
      {children}
      {zoom &&
        createPortal(
          <Dialog className="photo-viewer" title={zoom.label} onClose={() => setZoom(null)}>
            <img src={zoom.url} alt={zoom.label} />
          </Dialog>,
          document.body,
        )}
    </div>
  );
}

export function ReviewPhotos({ review }) {
  if (!review.image_ids?.length) return null;
  return (
    <PhotoStrip
      photos={review.image_ids}
      path={`/reviews/${review.id}/images/`}
      label="Ảnh đánh giá"
    />
  );
}

export function ReturnPhotos({ claim }) {
  const { session } = useStore();
  if (!claim.image_ids?.length || !session?.token) return null;
  return (
    <div className="return-photos">
      <b>Ảnh minh chứng</b>
      <PhotoStrip
        photos={claim.image_ids}
        path={`/orders/returns/${claim.id}/images/`}
        token={session.token}
        label="Ảnh minh chứng"
      />
    </div>
  );
}

export function PhotoPicker({ photos, onChange, reviewId, evidence = false, disabled }) {
  const input = useRef(null);
  const [error, setError] = useState('');
  const label = evidence ? 'Ảnh minh chứng' : 'Ảnh đánh giá';
  function add(event) {
    const files = [...event.target.files];
    event.target.value = '';
    if (!files.length) return;
    if (files.length + photos.length > maxPhotos) return setError('Bạn có thể chọn tối đa 3 ảnh.');
    if (files.some((file) => !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)))
      return setError('Hãy chọn ảnh JPG, PNG hoặc WebP.');
    if (files.some((file) => !file.size || file.size > 5 * 1024 * 1024))
      return setError('Ảnh không được trống hoặc lớn hơn 5 MB.');
    setError('');
    onChange([...photos, ...files]);
  }
  function remove(index) {
    setError('');
    onChange(photos.filter((_, i) => i !== index));
  }
  return (
    <div className="photo-picker" role="group" aria-label={label}>
      <div className="photo-heading">
        <span>
          {label} <span className="muted">(tùy chọn)</span>
        </span>
        <span aria-live="polite">
          {photos.length}/{maxPhotos}
        </span>
      </div>
      <input
        hidden
        type="file"
        multiple
        accept="image/jpeg,image/png,image/webp"
        ref={input}
        aria-label={label}
        onChange={add}
        disabled={disabled}
      />
      <PhotoStrip
        photos={photos}
        path={`/reviews/${reviewId}/images/`}
        label={label}
        onRemove={disabled ? null : remove}
      >
        {photos.length < maxPhotos && (
          <button
            type="button"
            className="photo-add"
            onClick={() => input.current.click()}
            disabled={disabled}
          >
            <ImagePlus size={19} aria-hidden="true" />
            Thêm ảnh
          </button>
        )}
      </PhotoStrip>
      <small>JPG, PNG hoặc WebP · Tối đa 5 MB và 4096 × 4096 px mỗi ảnh.</small>
      {evidence && <small>Chỉ bạn và quản trị viên xem được ảnh này.</small>}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
