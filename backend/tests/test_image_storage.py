import tempfile
import unittest
from pathlib import Path

from app.core.config import settings
from app.shared.image_storage import upload_image_bytes


class ImageStorageTests(unittest.IsolatedAsyncioTestCase):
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
