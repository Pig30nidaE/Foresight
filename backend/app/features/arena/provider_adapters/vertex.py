"""Grok and Mistral on Vertex AI, through Google login instead of an API key."""
import asyncio
import threading

from . import chat_completions
from .common import REQUEST_TIMEOUT_SECONDS, ProviderInterrupted

_SCOPES = ("https://www.googleapis.com/auth/cloud-platform",)
_lock = threading.Lock()
_credentials = None


def _access_token() -> str:
    """A current access token; google-auth renews it shortly before it expires."""
    global _credentials
    # Imported here so that only the process that calls models needs a login.
    import google.auth
    from google.auth.transport.requests import Request
    with _lock:
        if _credentials is None:
            _credentials, _ = google.auth.default(scopes=_SCOPES)
        if not _credentials.valid:
            _credentials.refresh(Request())
        return _credentials.token


async def request_move(model, prompt, on_summary, *, key, effort, endpoint,
                       total_timeout=REQUEST_TIMEOUT_SECONDS):
    """`key` is the project ID, already part of `endpoint`; the token is what authenticates."""
    from google.auth.exceptions import GoogleAuthError, TransportError
    try:
        token = await asyncio.to_thread(_access_token)
    except TransportError:
        raise ProviderInterrupted("provider_stream_interrupted") from None
    except GoogleAuthError:
        raise ProviderInterrupted("provider_auth") from None
    return await chat_completions.request_move(model, prompt, on_summary, provider="vertex", key=token,
                                               effort=effort, endpoint=endpoint, total_timeout=total_timeout)
