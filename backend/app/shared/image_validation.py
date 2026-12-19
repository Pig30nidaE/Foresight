from io import BytesIO

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.datastructures import Headers
from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

Image.MAX_IMAGE_PIXELS = 20_000_000
IMAGE_BYTES = 5 * 1024 * 1024
BOARD_IMAGE_BYTES = 10 * 1024 * 1024
_MULTIPART_OVERHEAD = 64 * 1024


class UploadBodyLimit:
    """Bound the request before FastAPI spools multipart files, even without Content-Length."""

    def __init__(self, app: ASGIApp, limits: dict[str, int]) -> None:
        self.app = app
        self.limits = limits

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        limit = self.limits.get(scope["path"].removeprefix(scope.get("root_path", "")))
        if limit is None:
            return await self.app(scope, receive, send)

        remaining = limit + _MULTIPART_OVERHEAD
        length = Headers(scope=scope).get("content-length")
        if length is not None and int(length) > remaining:
            response = JSONResponse({"detail": "File too large"}, status_code=400)
            return await response(scope, receive, send)

        async def bounded_receive() -> Message:
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                # Starlette closes any already-spooled files on MultiPartException.
                raise MultiPartException("File too large")
            return message

        await self.app(scope, bounded_receive, send)


async def read_upload_bytes_with_limit(file: UploadFile, *, max_bytes: int) -> bytes:
    # The envelope allowance is not part of the file's own size limit.
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File too large")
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
