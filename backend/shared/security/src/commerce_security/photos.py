"""Bounded, metadata-free image uploads for reviews and private return evidence."""

from hashlib import sha256
from io import BytesIO
from typing import TypeVar

from fastapi import File, Form, HTTPException, Response, UploadFile
from PIL import Image, ImageOps
from pydantic import BaseModel, ValidationError

MAX_IMAGES = 3
MAX_BYTES = 5 * 1024 * 1024
Payload = TypeVar("Payload", bound=BaseModel)


class PhotoForm:
    def __init__(
        self,
        payload: str = Form(max_length=16384),
        images: list[UploadFile] = File(min_length=1, max_length=MAX_IMAGES),
    ):
        self.payload = payload
        self.images = images

    def parse(self, model: type[Payload]) -> Payload:
        try:
            return model.model_validate_json(self.payload)
        except ValidationError as exc:
            raise HTTPException(422, "Vui lòng kiểm tra lại nội dung gửi kèm ảnh.") from exc


def prepare_photos(files: list[UploadFile], *, kept: int = 0) -> list[tuple[str, bytes]]:
    if len(files) + kept > MAX_IMAGES:
        raise HTTPException(422, "Bạn có thể gửi tối đa 3 ảnh.")
    prepared = []
    for file in files:
        raw = file.file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise HTTPException(413, "Dung lượng mỗi ảnh tối đa 5 MB.")
        try:
            with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as source:
                if max(source.size) > 4096 or getattr(source, "is_animated", False):
                    raise ValueError("Invalid dimensions or animated image")
                source.thumbnail((1600, 1600))
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.info.clear()
                output = BytesIO()
                image.save(output, format="WEBP", quality=82)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise HTTPException(
                422, "Chọn ảnh tĩnh JPG, PNG hoặc WebP hợp lệ, tối đa 4096 × 4096 pixel."
            ) from exc
        prepared.append((sha256(raw).hexdigest(), output.getvalue()))
    return prepared


def photo_response(data: bytes | None) -> Response:
    if data is None:
        raise HTTPException(404, "Không tìm thấy ảnh.")
    return Response(
        content=data,
        media_type="image/webp",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
