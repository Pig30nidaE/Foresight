import os
import re
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx
from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError
from azure.storage.blob import BlobServiceClient, ContentSettings
from fastapi import HTTPException, status
from starlette.concurrency import run_in_threadpool

from app.core.config import settings

_SAFE_PREFIX = re.compile(r"[^A-Za-z0-9/_-]+")


def _is_local_host_base_url(base_url: str | None) -> bool:
    raw = (base_url or "").strip()
    if not raw:
        return False
    try:
        host = (urlparse(raw).hostname or "").strip().lower()
    except Exception:
        return False
    return host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local")


def _safe_object_prefix(value: str | None) -> str:
    raw = (value or "").strip().strip("/") or "profile"
    cleaned = _SAFE_PREFIX.sub("-", raw).strip("/")
    return cleaned or "profile"


def _default_data_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "data"


def _configured_uploads_dir() -> Path:
    if settings.LOCAL_UPLOADS_DIR.strip():
        return Path(settings.LOCAL_UPLOADS_DIR).expanduser()
    if settings.APP_DATA_DIR.strip():
        return Path(settings.APP_DATA_DIR).expanduser() / "forum_uploads"
    return _default_data_dir() / "forum_uploads"


async def upload_image_bytes(
    data: bytes,
    *,
    content_type: str,
    original_filename: str,
    public_base_url: str | None = None,
    object_prefix: str = "profile",
) -> str:
    ext_by_mime = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
    }
    ext = ext_by_mime.get(content_type.lower())
    if ext is None:
        ext = os.path.splitext(original_filename)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
        ext = ".bin"
    object_name = f"{uuid.uuid4().hex}{ext}"

    safe_prefix = _safe_object_prefix(object_prefix)

    supabase_url = (settings.SUPABASE_URL or "").strip().rstrip("/")
    supabase_service_key = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
    if supabase_url and supabase_service_key:
        bucket = (settings.SUPABASE_STORAGE_BUCKET or "avatars").strip()
        object_key = f"{safe_prefix}/{object_name}"
        upload_url = f"{supabase_url}/storage/v1/object/{bucket}/{object_key}"
        headers = {
            "Authorization": f"Bearer {supabase_service_key}",
            "apikey": supabase_service_key,
            "Content-Type": content_type,
            "x-upsert": "true",
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                # A redirect is not an acknowledgement. Never forward storage credentials to it.
                async with client.stream("POST", upload_url, content=data, headers=headers) as response:
                    response.raise_for_status()
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise HTTPException(status_code=502, detail="Image storage upload failed") from exc
        public_base = (settings.SUPABASE_STORAGE_PUBLIC_BASE_URL or "").strip().rstrip("/")
        if public_base:
            return f"{public_base}/{object_key}"
        return f"{supabase_url}/storage/v1/object/public/{bucket}/{object_key}"

    conn = (settings.AZURE_STORAGE_CONNECTION_STRING or "").strip()
    blob_name = f"{safe_prefix}/{object_name}"

    # Local fallback for single-VM deployments without remote object storage.
    if not conn:
        local_uploads_enabled = settings.LOCAL_UPLOADS_ENABLED or _is_local_host_base_url(public_base_url)
        if not local_uploads_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Image storage unavailable",
            )
        try:
            await run_in_threadpool(_write_local, _configured_uploads_dir() / blob_name, data)
        except OSError as exc:
            raise HTTPException(status_code=503, detail="Image storage unavailable") from exc
        base = (settings.LOCAL_UPLOADS_PUBLIC_BASE_URL or public_base_url or "").strip().rstrip("/")
        if base:
            return f"{base}/uploads/{blob_name}"
        return f"/uploads/{blob_name}"

    container = (settings.AZURE_STORAGE_CONTAINER or "forum-uploads").strip()

    try:
        return await run_in_threadpool(_upload_azure, conn, container, blob_name, data, content_type)
    except (AzureError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Image storage upload failed") from exc


def _write_local(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    file = path.open("xb")
    try:
        with file:
            file.write(data)
    except OSError:
        path.unlink(missing_ok=True)
        raise


def _upload_azure(conn: str, container: str, blob_name: str, data: bytes, content_type: str) -> str:
    with BlobServiceClient.from_connection_string(conn) as bsc:
        container_client = bsc.get_container_client(container)
        blob = container_client.get_blob_client(blob_name)
        metadata = ContentSettings(content_type=content_type)
        try:
            blob.upload_blob(data, content_settings=metadata, overwrite=True)
        except ResourceNotFoundError as exc:
            if exc.error_code != "ContainerNotFound":
                raise
            try:
                container_client.create_container()
            except ResourceExistsError:
                pass  # Concurrent first upload created the container.
            blob.upload_blob(data, content_settings=metadata, overwrite=True)

    base = (settings.AZURE_STORAGE_PUBLIC_BASE_URL or "").strip().rstrip("/")
    if base:
        return f"{base}/{blob_name}"
    account = bsc.account_name
    return f"https://{account}.blob.core.windows.net/{container}/{blob_name}"
