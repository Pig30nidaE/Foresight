from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image, features

from app.shared.image_validation import (
    open_upload_image,
    read_upload_bytes_with_limit,
    sanitize_upload_image_bytes,
)


@pytest.mark.anyio
async def test_upload_limit_accepts_exact_size_and_rejects_one_byte_over():
    file = UploadFile(BytesIO(b"12345"))
    assert await read_upload_bytes_with_limit(file, max_bytes=5) == b"12345"
    await file.seek(0)
    with pytest.raises(HTTPException) as error:
        await read_upload_bytes_with_limit(file, max_bytes=4)
    assert error.value.status_code == 400
    await file.close()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"] + (["WEBP"] if features.check("webp") else []))
def test_orientation_applied_before_removing_private_metadata(fmt):
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "Private Photographer"
    raw = BytesIO()
    with Image.new("RGB", (8, 4), "blue") as image:
        image.save(raw, format=fmt, exif=exif)
    data, mime = sanitize_upload_image_bytes(raw.getvalue())
    assert mime == f"image/{fmt.lower()}"
    with Image.open(BytesIO(data)) as public:
        assert public.size == (4, 8)
        assert not public.getexif()
        assert b"Private Photographer" not in data


@pytest.mark.parametrize("fmt", ["GIF", "PNG"])
def test_palette_transparency_survives_without_comments(fmt):
    raw = BytesIO()
    with Image.new("P", (4, 4), 0) as image:
        image.putpalette([0, 0, 0, 255, 255, 255])
        image.putpixel((2, 2), 1)
        image.save(raw, format=fmt, transparency=0, comment=b"Private Photographer")
    data, mime = sanitize_upload_image_bytes(raw.getvalue())
    assert mime == f"image/{fmt.lower()}"
    assert b"Private Photographer" not in data
    with Image.open(BytesIO(data)) as public:
        rgba = public.convert("RGBA")
        assert rgba.getpixel((0, 0))[3] == 0
        assert rgba.getpixel((2, 2))[3] == 255


def test_corrupt_image_or_mismatched_format_is_not_published():
    raw = BytesIO()
    with Image.new("RGB", (4, 4)) as image:
        image.save(raw, format="PNG")
    with pytest.raises(HTTPException) as error:
        sanitize_upload_image_bytes(raw.getvalue()[:18])
    assert error.value.status_code == 400
    with pytest.raises(HTTPException) as error:
        open_upload_image(raw.getvalue(), ("JPEG",))
    assert error.value.status_code == 400
