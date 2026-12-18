from io import BytesIO

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 20_000_000


async def read_upload_bytes_with_limit(file: UploadFile, *, max_bytes: int) -> bytes:
    # UploadFile wraps a seekable spooled file, not the incoming network stream.
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File too large")
    return data


def open_upload_image(data: bytes, formats: tuple[str, ...]) -> Image.Image:
    """Detect via the allowed decoders, not the filename or declared MIME."""
    try:
        image = Image.open(BytesIO(data), formats=formats)
    except UnidentifiedImageError as exc:
        raise HTTPException(status_code=400, detail="Unsupported file type") from exc
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError) as exc:
        raise HTTPException(status_code=400, detail="Invalid image payload") from exc
    try:
        if image.width * image.height > Image.MAX_IMAGE_PIXELS:
            raise Image.DecompressionBombError("Image exceeds the pixel limit")
        ImageOps.exif_transpose(image, in_place=True)
        # PNG and GIF writers otherwise copy private EXIF and comments.
        image.info = {k: v for k, v in image.info.items() if k == "transparency"}
        return image
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError) as exc:
        image.close()
        raise HTTPException(status_code=400, detail="Invalid image payload") from exc


def sanitize_upload_image_bytes(data: bytes) -> tuple[bytes, str]:
    with open_upload_image(data, ("JPEG", "PNG", "GIF", "WEBP")) as image:
        fmt = image.format
        options: dict[str, object] = {}
        if fmt == "JPEG":
            options.update(quality=92, optimize=True)
        elif fmt == "PNG":
            options.update(optimize=True)
        elif fmt == "WEBP":
            options.update(quality=90, method=6)
        normalized = image.convert("RGB") if fmt == "JPEG" and image.mode not in ("RGB", "L") else image
        out = BytesIO()
        normalized.save(out, format=fmt, **options)
        return out.getvalue(), Image.MIME[fmt]
