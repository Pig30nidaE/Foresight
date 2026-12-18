import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, features

from app.core.config import settings
from app.shared.image_storage import upload_image_bytes


class ImageStorageTests(unittest.IsolatedAsyncioTestCase):
    async def test_local_upload_preserves_image_and_corrupt_bytes(self):
        samples = []
        formats = [("PNG", "png"), ("JPEG", "jpg"), ("GIF", "gif")]
        if features.check("webp"):
            formats.append(("WEBP", "webp"))
        with Image.new("RGB", (8, 8), "white") as image:
            for image_format, extension in formats:
                with io.BytesIO() as buffer:
                    image.save(buffer, format=image_format)
                    samples.append((buffer.getvalue(), f"image/{image_format.lower()}", extension))
        samples.append((b"\x89PNG\r\n\x1a\ncorrupt", "image/png", "png"))

        with tempfile.TemporaryDirectory() as tmp:
            with patch.multiple(
                settings,
                SUPABASE_URL="",
                SUPABASE_SERVICE_ROLE_KEY="",
                AZURE_STORAGE_CONNECTION_STRING="",
                LOCAL_UPLOADS_ENABLED=True,
                LOCAL_UPLOADS_DIR=tmp,
                LOCAL_UPLOADS_PUBLIC_BASE_URL="",
            ):
                stored_paths = set()
                for data, content_type, extension in samples:
                    url = await upload_image_bytes(
                        data,
                        content_type=content_type,
                        original_filename=f"board.{extension}",
                        object_prefix="chess/boards",
                    )
                    self.assertTrue(url.startswith("/uploads/chess/boards/"))
                    self.assertTrue(url.endswith(f".{extension}"))
                    stored = Path(tmp) / "chess" / "boards" / Path(url).name
                    self.assertNotIn(stored, stored_paths)
                    stored_paths.add(stored)
                    self.assertEqual(stored.read_bytes(), data)
                self.assertEqual(set((Path(tmp) / "chess" / "boards").iterdir()), stored_paths)
        self.assertFalse(Path(tmp).exists())

    async def test_local_upload_uses_configured_public_base_and_detected_extension(self):
        old_values = {
            "SUPABASE_URL": settings.SUPABASE_URL,
            "SUPABASE_SERVICE_ROLE_KEY": settings.SUPABASE_SERVICE_ROLE_KEY,
            "AZURE_STORAGE_CONNECTION_STRING": settings.AZURE_STORAGE_CONNECTION_STRING,
            "LOCAL_UPLOADS_ENABLED": settings.LOCAL_UPLOADS_ENABLED,
            "LOCAL_UPLOADS_DIR": settings.LOCAL_UPLOADS_DIR,
            "LOCAL_UPLOADS_PUBLIC_BASE_URL": settings.LOCAL_UPLOADS_PUBLIC_BASE_URL,
        }
        with tempfile.TemporaryDirectory() as tmp:
            try:
                settings.SUPABASE_URL = ""
                settings.SUPABASE_SERVICE_ROLE_KEY = ""
                settings.AZURE_STORAGE_CONNECTION_STRING = ""
                settings.LOCAL_UPLOADS_ENABLED = True
                settings.LOCAL_UPLOADS_DIR = tmp
                settings.LOCAL_UPLOADS_PUBLIC_BASE_URL = "https://api.example.com/"

                url = await upload_image_bytes(
                    b"image-bytes",
                    content_type="image/png",
                    original_filename="avatar.jpg",
                    public_base_url="https://internal.example.test/",
                    object_prefix="forum-post",
                )

                self.assertTrue(url.startswith("https://api.example.com/uploads/forum-post/"))
                self.assertTrue(url.endswith(".png"))
                stored = Path(tmp) / "forum-post" / Path(url).name
                self.assertEqual(stored.read_bytes(), b"image-bytes")
            finally:
                for key, value in old_values.items():
                    setattr(settings, key, value)


if __name__ == "__main__":
    unittest.main()
