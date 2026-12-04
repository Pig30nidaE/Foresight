from io import BytesIO

import magic
from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 20_000_000


async def read_upload_bytes_with_limit(file: UploadFile, *, max_bytes: int) -> bytes:
    data = bytearray()
    chunk_size = 1024 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File too large",
            )
    return bytes(data)


def detect_allowed_image_mime(data: bytes, allowed_mime: frozenset[str]) -> str:
    mime = magic.from_buffer(data, mime=True)
    if mime not in allowed_mime:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type",
        )
    return mime


def sanitize_upload_image_bytes(data: bytes, mime: str) -> bytes:
    save_format_by_mime = {
        "image/jpeg": "JPEG",
        "image/png": "PNG",
        "image/gif": "GIF",
        "image/webp": "WEBP",
    }
    save_format = save_format_by_mime.get(mime)
    if save_format is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type",
        )

    try:
        with Image.open(BytesIO(data)) as image:
            normalized = ImageOps.exif_transpose(image)
            if save_format == "JPEG" and normalized.mode not in ("RGB", "L"):
                normalized = normalized.convert("RGB")

            out = BytesIO()
            save_kwargs: dict[str, object] = {"format": save_format}
            if save_format == "JPEG":
                save_kwargs.update({"quality": 92, "optimize": True, "exif": b""})
            elif save_format == "PNG":
                save_kwargs.update({"optimize": True})
            elif save_format == "WEBP":
                save_kwargs.update({"quality": 90, "method": 6, "exif": b""})

            normalized.save(out, **save_kwargs)
            return out.getvalue()
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image payload",
        ) from exc
