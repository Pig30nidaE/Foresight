"""Operator-initiated, read-only discovery from documented provider APIs."""
import json

import httpx

from .provider_policy import (PROVIDERS, anthropic_headers, baze_path, gemini_uses_vertex, provider_configuration,
                              valid_api_model_id)


class ProviderCatalogError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


# Fixed URLs prevent credentials from being sent to an operator-supplied host.
_SOURCES = {
    "openai": ("https://api.openai.com/v1/models", "https://platform.openai.com/docs/api-reference/models/list"),
    "anthropic": ("https://api.anthropic.com/v1/models?limit=1000", "https://platform.claude.com/docs/en/api/http/models/list"),
    "google": ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000", "https://ai.google.dev/api/models"),
    "groq": ("https://api.groq.com/openai/v1/models", "https://console.groq.com/docs/api-reference#models-list"),
    "vercel": ("https://ai-gateway.vercel.sh/v1/models", "https://vercel.com/docs/ai-gateway/sdks-and-apis/rest-api#list-models"),
    "cerebras": ("https://api.cerebras.ai/v1/models", "https://inference-docs.cerebras.ai/api-reference/models/list-models"),
    "meta": ("https://api.meta.ai/v1/models", "https://dev.meta.ai/docs/models"),
    "ollama": ("https://ollama.com/v1/models", "https://docs.ollama.com/cloud"),
    "baze": ("https://factchat-cloud.mindlogic.ai/v1/gateway/models/?type=llm", "https://docs.mindlogic.ai/docs/general/api-gateway/getting-started/models"),
}
_MANUAL_DOCS = {
    "nvidia": "https://docs.api.nvidia.com/nim/reference/llm-apis",
    "lg": "https://docs.exaone.ai/",
    "upstage": "https://console.upstage.ai/docs/models",
    "vertex": "https://docs.cloud.google.com/vertex-ai/generative-ai/docs/partner-models/use-partner-models",
}
_MAX_BYTES = 2 * 1024 * 1024
_MAX_MODELS = 1000


def provider_catalog() -> list[dict]:
    return [{"id": name, "label": policy.label or policy.company, "key_env": policy.key_env,
             "key_configured": provider_configuration(name)[1] is None,
             "docs_url": _SOURCES[name][1] if name in _SOURCES else _MANUAL_DOCS[name],
             "discovery": name in _SOURCES and not (name == "google" and gemini_uses_vertex())}
            for name, policy in PROVIDERS.items()]


async def discover_models(provider: str) -> list[dict]:
    if provider not in PROVIDERS:
        raise ProviderCatalogError(404, "Provider not found")
    # Vertex AI lists publisher models only with OAuth, not with an API key.
    if provider not in _SOURCES or (provider == "google" and gemini_uses_vertex()):
        raise ProviderCatalogError(409, "Model discovery is not available for this provider")
    key, reason = provider_configuration(provider)
    if reason is not None:
        raise ProviderCatalogError(409, reason)
    headers = {"Authorization": f"Bearer {key}"}
    if provider == "anthropic":
        headers = anthropic_headers(key, direct=True)
    elif provider == "google":
        headers = {"x-goog-api-key": key}
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            async with client.stream("GET", _SOURCES[provider][0], headers=headers) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > _MAX_BYTES:
                        raise ValueError("Catalog too large")
        payload = json.loads(body)
        entries = payload.get("models" if provider == "google" else "data")
        if not isinstance(entries, list):
            raise ValueError("Invalid catalog")
        ids = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if provider == "baze" and entry.get("type") != "llm":
                continue
            if provider == "vercel" and entry.get("type") != "language":
                continue
            if provider == "google":
                if "generateContent" not in entry.get("supportedGenerationMethods", []):
                    continue
                name = entry.get("name", "")
                model_id = name.removeprefix("models/") if isinstance(name, str) and name.startswith("models/") else ""
            else:
                model_id = entry.get("id")
            if isinstance(model_id, str) and valid_api_model_id(provider, model_id):
                endpoints = entry.get("endpoints")
                if provider == "baze" and isinstance(endpoints, list) and baze_path(model_id) not in endpoints:
                    continue
                ids.add(model_id)
            if len(ids) >= _MAX_MODELS:
                break
        return [{"api_model_id": model_id} for model_id in sorted(ids)]
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        raise ProviderCatalogError(502, "Provider model discovery failed") from None
