"""Provider credentials and the immutable per-match execution contract."""
from dataclasses import dataclass
import os
import re
from typing import Literal, TypedDict

Effort = Literal["low", "medium", "high"]
Provider = Literal["openai", "anthropic", "google", "vertex", "groq", "alibaba", "nvidia", "vercel", "cerebras", "lg", "baze"]
EFFORTS = ("low", "medium", "high")
_ID_SEGMENT = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
MODEL_ID_PATTERN = rf"^{_ID_SEGMENT}$"
API_MODEL_ID_PATTERN = rf"^{_ID_SEGMENT}(?:/{_ID_SEGMENT})?$"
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
    label: str | None = None


PROVIDERS = {
    "openai": ProviderPolicy("OpenAI", "OPENAI_API_KEY"),
    "anthropic": ProviderPolicy("Anthropic", "ANTHROPIC_API_KEY", label="Anthropic (Claude API)"),
    "google": ProviderPolicy("Google", "GEMINI_API_KEY"),
    "vertex": ProviderPolicy("Google Cloud (Vertex AI)", "VERTEX_AI_API_KEY"),
    "groq": ProviderPolicy("Groq", "GROQ_API_KEY", namespaced_ids=True),
    "alibaba": ProviderPolicy("Alibaba", "DASHSCOPE_API_KEY"),
    "nvidia": ProviderPolicy("NVIDIA", "NVIDIA_API_KEY", namespaced_ids=True),
    "vercel": ProviderPolicy("Vercel AI Gateway", "AI_GATEWAY_API_KEY", namespaced_ids=True),
    "cerebras": ProviderPolicy("Cerebras", "CEREBRAS_API_KEY"),
    "lg": ProviderPolicy("LG AI Research", "EXAONE_API_KEY"),
    "baze": ProviderPolicy("BAZE API Gateway", "BAZE_API_KEY", namespaced_ids=True),
}
PROVIDER_COMPANIES = {
    **{name: policy.company for name, policy in PROVIDERS.items()},
    "minimax": "MiniMax", "zhipu": "Zhipu AI",
}
LEGACY_OPENAI_MODELS = frozenset(("gpt-6.1-terra", "gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra"))


def anthropic_headers(key: str, *, direct: bool) -> dict[str, str]:
    headers = {"x-api-key": key, "anthropic-version": "2026-10-21"}
    if direct and (workspace_id := os.getenv("ANTHROPIC_WORKSPACE_ID", "").strip()):
        headers["anthropic-workspace-id"] = workspace_id
    return headers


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
    pattern = API_MODEL_ID_PATTERN if policy and policy.namespaced_ids else MODEL_ID_PATTERN
    return (len(api_model_id) <= 100 and re.fullmatch(pattern, api_model_id) is not None
            and (provider != "vertex" or api_model_id.startswith("gemini-")))


def provider_configuration(provider: str) -> tuple[str, str | None, str | None]:
    policy = PROVIDERS[provider]
    key = os.getenv(policy.key_env, "").strip()
    if not key:
        return "", None, f"{policy.key_env} is not configured"
    if provider != "vertex":
        return key, None, None

    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        return "", None, "GOOGLE_CLOUD_PROJECT must be a valid Google Cloud project ID"
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "").strip() or "global"
    if location == "global":
        host = "aiplatform.googleapis.com"
    elif location in ("us", "eu"):
        host = f"aiplatform.{location}.rep.googleapis.com"
    elif re.fullmatch(r"[a-z]+-[a-z]+[0-9]+", location):
        host = f"{location}-aiplatform.googleapis.com"
    else:
        return "", None, "GOOGLE_CLOUD_LOCATION must be global, us, eu, or a Google Cloud region"
    return key, f"https://{host}/v1/projects/{project}/locations/{location}/publishers/google/models", None


def provider_access(provider: str, api_model_id: str, reasoning_effort: str) -> tuple[str, str | None, str | None]:
    """Resolve only this provider's key and endpoint, never another provider's credentials."""
    if provider not in PROVIDERS:
        return "", None, "Provider adapter is not supported"
    if reasoning_effort not in EFFORTS or not valid_api_model_id(provider, api_model_id):
        return "", None, "Unsupported model or reasoning effort"
    key, vertex_models, reason = provider_configuration(provider)
    if reason is not None:
        return "", None, reason
    if vertex_models is not None:
        return key, f"{vertex_models}/{api_model_id}:streamGenerateContent?alt=sse", None
    if provider == "baze":
        return key, _BAZE_ORIGIN + baze_path(api_model_id, stream=True), None
    return key, None, None


def legacy_runtime(model: str) -> RuntimeModel | None:
    if model not in LEGACY_OPENAI_MODELS:
        return None
    return {"id": model, "provider": "openai", "api_model_id": model, "reasoning_effort": "medium"}
