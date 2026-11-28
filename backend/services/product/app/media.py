import io
import os
import re
import warnings
from pathlib import Path
from uuid import uuid4

from commerce_security import require_admin
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

router = APIRouter()
MAX_BYTES = 5 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 16_777_216


def directory():
    return Path(os.getenv("MEDIA_ROOT", str(Path(__file__).resolve().parents[1] / "media")))


@router.post("/products/media", status_code=201, dependencies=[Depends(require_admin)])
async def upload_image(file: UploadFile = File(...)):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Ảnh tối đa 5 MiB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if (
                    source.format not in ("JPEG", "PNG", "WEBP")
                    or source.width > 4096
                    or source.height > 4096
                ):
                    raise ValueError("Unsupported image")
                source.load()
                image = source.convert("RGB")
                image.thumbnail((2000, 2000))
                output = io.BytesIO()
                image.save(output, format="WEBP", quality=85)
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise HTTPException(
            422, "Chọn ảnh JPEG, PNG hoặc WebP hợp lệ, kích thước tối đa 4096 × 4096."
        )
    filename = f"{uuid4().hex}.webp"
    try:
        directory().mkdir(parents=True, exist_ok=True)
        (directory() / filename).write_bytes(output.getvalue())
    except OSError as error:
        raise HTTPException(503, "Chưa lưu được ảnh. Vui lòng thử lại.") from error
    return {"image_url": f"/products/media/{filename}"}


@router.get("/products/media/{filename}", include_in_schema=False)
def image_file(filename: str):
    if not re.fullmatch(r"[a-f0-9]{32}\.webp", filename):
        raise HTTPException(404, "Image not found")
    path = directory() / filename
    if not path.is_file():
        raise HTTPException(404, "Image not found")
    return FileResponse(
        path,
        media_type="image/webp",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
