"""Provider credentials and the immutable per-match execution contract."""
from dataclasses import dataclass
import os
import re
from typing import Literal, TypedDict

Effort = Literal["low", "medium", "high"]
Provider = Literal["openai", "anthropic", "google", "groq", "nvidia", "vercel", "cerebras", "lg", "baze", "vertex", "meta", "upstage", "ollama"]
EFFORTS = ("low", "medium", "high")
_ID_SEGMENT = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
MODEL_ID_PATTERN = rf"^{_ID_SEGMENT}$"
API_MODEL_ID_PATTERN = rf"^{_ID_SEGMENT}(?:/{_ID_SEGMENT})?$"
TAGGED_MODEL_ID_PATTERN = rf"^{_ID_SEGMENT}(?::{_ID_SEGMENT})?$"  # Ollama: name:version
# Same request and stream format as OpenAI, including public reasoning summaries.
META_RESPONSES = "https://api.meta.ai/v1/responses"
# Not a credential: the Google Cloud project billed for Grok and Mistral.
VERTEX_PARTNER_PROJECT = "VERTEX_PROJECT_ID"
_BAZE_ORIGIN = "https://factchat-cloud.mindlogic.ai"
_BAZE_PATHS = {
    "openai": "/v1/gateway/responses/",
    "anthropic": "/v1/gateway/claude/v1/messages/",
    "baze": "/v1/gateway/chat/completions/",
}


class RuntimeModel(TypedDict):
    id: str
    provider: str
    api_model_id: str
    reasoning_effort: str


@dataclass(frozen=True)
class ProviderPolicy:
    company: str
    key_env: str
    namespaced_ids: bool = False
    tagged_ids: bool = False
    label: str | None = None


PROVIDERS = {
    "openai": ProviderPolicy("OpenAI", "OPENAI_API_KEY"),
    "anthropic": ProviderPolicy("Anthropic", "ANTHROPIC_API_KEY", label="Anthropic (Claude API)"),
    "google": ProviderPolicy("Google", "GEMINI_API_KEY"),
    # Grok and Mistral use VERTEX_PARTNER_PROJECT and Google login instead of this key.
    "vertex": ProviderPolicy("Google Cloud (Vertex AI)", "VERTEX_AI_API_KEY"),
    "groq": ProviderPolicy("Groq", "GROQ_API_KEY", namespaced_ids=True),
    "nvidia": ProviderPolicy("NVIDIA", "NVIDIA_API_KEY", namespaced_ids=True),
    "vercel": ProviderPolicy("Vercel AI Gateway", "AI_GATEWAY_API_KEY", namespaced_ids=True),
    "cerebras": ProviderPolicy("Cerebras", "CEREBRAS_API_KEY"),
    "lg": ProviderPolicy("LG AI Research", "EXAONE_API_KEY"),
    "baze": ProviderPolicy("BAZE API Gateway", "BAZE_API_KEY", namespaced_ids=True),
    "meta": ProviderPolicy("Meta", "META_API_KEY"),
    "upstage": ProviderPolicy("Upstage", "UPSTAGE_API_KEY"),
    "ollama": ProviderPolicy("Ollama", "OLLAMA_API_KEY", tagged_ids=True),
}
PROVIDER_COMPANIES = {
    **{name: policy.company for name, policy in PROVIDERS.items()},
    # No adapter: kept so that models and games registered earlier can still be shown.
    "minimax": "MiniMax", "zhipu": "Zhipu AI", "alibaba": "Alibaba",
}
LEGACY_OPENAI_MODELS = frozenset(("gpt-6.1-terra", "gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra"))


def anthropic_headers(key: str, *, direct: bool) -> dict[str, str]:
    """`direct` is Anthropic's own API. BAZE never gets our workspace."""
    headers = {"x-api-key": key, "anthropic-version": "2026-10-21"}
    # Needed only when the key is not scoped to a single workspace.
    if direct and (workspace_id := os.getenv("ANTHROPIC_WORKSPACE_ID", "").strip()):
        headers["anthropic-workspace-id"] = workspace_id
    return headers


def gemini_uses_vertex() -> bool:
    """Vertex AI and AI Studio issue different keys for different hosts."""
    return os.getenv("GEMINI_USE_VERTEX", "").strip() == "1"


def vertex_partner(api_model_id: str) -> bool:
    """Grok and Mistral on Vertex AI need Google login; Gemini there uses an API key."""
    return api_model_id.startswith(("grok-", "mistral-"))


def _vertex_partner_endpoint(project: str, api_model_id: str) -> str:
    if api_model_id.startswith("grok-"):
        return f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/endpoints/openapi/chat/completions"
    # Medium 3 answers 404 in us-central1, the other region that serves Mistral.
    return (f"https://europe-west4-aiplatform.googleapis.com/v1/projects/{project}/locations/europe-west4"
            f"/publishers/mistralai/models/{api_model_id}:streamRawPredict")


def baze_adapter(api_model_id: str) -> str:
    # GPT Audio is Chat-only. Haiku 4.5 does not support Arena's adaptive
    # Messages request. Preserve the existing native paths for other GPT/Claude.
    if api_model_id.startswith(("gpt-audio-", "claude-haiku-4-5")):
        return "baze"
    if api_model_id.startswith("claude-"):
        return "anthropic"
    if api_model_id.startswith("gemini-"):
        return "google"
    if api_model_id.startswith(("gpt-", "chatgpt-", "codex-")) or re.match(r"o[1-9]\d*(?:-|$)", api_model_id):
        return "openai"
    return "baze"


def baze_path(api_model_id: str, *, stream: bool = False) -> str:
    adapter = baze_adapter(api_model_id)
    if adapter == "google":
        # The catalog advertises generateContent; streaming is a separate method.
        method = "streamGenerateContent?alt=sse" if stream else "generateContent"
        return f"/v1/gateway/gemini/v1beta/models/{api_model_id}:{method}"
    return _BAZE_PATHS[adapter]


def valid_api_model_id(provider: str, api_model_id: str) -> bool:
    policy = PROVIDERS.get(provider)
    pattern = MODEL_ID_PATTERN
    if policy and policy.namespaced_ids:
        pattern = API_MODEL_ID_PATTERN
    elif policy and policy.tagged_ids:
        pattern = TAGGED_MODEL_ID_PATTERN
    return (len(api_model_id) <= 100 and re.fullmatch(pattern, api_model_id) is not None
            and (provider != "vertex" or api_model_id.startswith("gemini-") or vertex_partner(api_model_id)))


def _vertex_gemini_models() -> tuple[str, str | None]:
    """The base address of the Gemini models in the billed project, or why there is none."""
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        return "", "GOOGLE_CLOUD_PROJECT must be a valid Google Cloud project ID"
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "").strip() or "global"
    if location == "global":
        host = "aiplatform.googleapis.com"
    elif location in ("us", "eu"):
        host = f"aiplatform.{location}.rep.googleapis.com"
    elif re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", location):
        host = f"{location}-aiplatform.googleapis.com"
    else:
        return "", "GOOGLE_CLOUD_LOCATION must be global, us, eu, or a Google Cloud region"
    return f"https://{host}/v1/projects/{project}/locations/{location}/publishers/google/models", None


def provider_configuration(provider: str) -> tuple[str, str | None]:
    """The provider's key and what is missing. Vertex AI is ready when either kind of model is."""
    policy = PROVIDERS[provider]
    key = os.getenv(policy.key_env, "").strip()
    reason = None if key else f"{policy.key_env} is not configured"
    if provider == "vertex":
        if key:
            reason = _vertex_gemini_models()[1]
        if reason and (project := os.getenv(VERTEX_PARTNER_PROJECT, "").strip()):
            return project, None
    return ("", reason) if reason else (key, None)


def provider_access(provider: str, api_model_id: str, reasoning_effort: str) -> tuple[str, str | None, str | None]:
    """Resolve only this provider's key and endpoint, never another provider's credentials."""
    policy = PROVIDERS.get(provider)
    if policy is None:
        return "", None, "Provider adapter is not supported"
    if reasoning_effort not in EFFORTS or not valid_api_model_id(provider, api_model_id):
        return "", None, "Unsupported model or reasoning effort"
    if provider == "vertex":
        partner = vertex_partner(api_model_id)
        name = VERTEX_PARTNER_PROJECT if partner else policy.key_env
        key = os.getenv(name, "").strip()
        if not key:
            return "", None, f"{name} is not configured"
        if partner:
            return key, _vertex_partner_endpoint(key, api_model_id), None
        models, reason = _vertex_gemini_models()
        return ("", None, reason) if reason else (key, f"{models}/{api_model_id}:streamGenerateContent?alt=sse", None)
    key, reason = provider_configuration(provider)
    if reason is not None:
        return "", None, reason
    if provider == "baze":
        return key, _BAZE_ORIGIN + baze_path(api_model_id, stream=True), None
    if provider == "meta":
        return key, META_RESPONSES, None
    if provider == "google" and gemini_uses_vertex():
        return key, (f"https://aiplatform.googleapis.com/v1/publishers/google/models/{api_model_id}"
                     ":streamGenerateContent?alt=sse"), None
    return key, None, None


def legacy_runtime(model: str) -> RuntimeModel | None:
    if model not in LEGACY_OPENAI_MODELS:
        return None
    return {"id": model, "provider": "openai", "api_model_id": model, "reasoning_effort": "medium"}
