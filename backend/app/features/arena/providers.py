"""Policy-gated dispatch to stateless provider adapters."""
from functools import partial

from .provider_adapters import anthropic, chat_completions, google, openai, vertex
from .provider_adapters.common import (REQUEST_TIMEOUT_SECONDS, OutputBudgetExceeded,
                                       ProviderInterrupted, ProviderResult)
from .provider_adapters.session import release_capacity, wait_for_capacity, worker_session
from .provider_policy import RuntimeModel, baze_adapter, legacy_runtime, provider_access, vertex_partner

_ADAPTERS = {"openai": openai.request_move, "anthropic": anthropic.request_move,
             "google": google.request_move, "vertex": vertex.request_move,
             "meta": openai.request_move,
             "baze": partial(chat_completions.request_move, provider="baze"),
             **{provider: partial(chat_completions.request_move, provider=provider)
                for provider in chat_completions.ENDPOINTS}}


def _adapter(runtime: RuntimeModel) -> str:
    provider = runtime["provider"]
    if provider == "baze":
        return baze_adapter(runtime["api_model_id"])
    if provider == "vertex" and not vertex_partner(runtime["api_model_id"]):
        return "google"
    return provider


def requests_public_summary(configuration: RuntimeModel) -> bool:
    return (_adapter(configuration) in ("openai", "google", "anthropic", "meta")
            or chat_completions.publishes_reasoning(configuration["provider"], configuration["api_model_id"]))


def accepts_at_once(configuration: RuntimeModel | None) -> bool:
    """Whether silence means the request was lost. Others may send headers only after thinking."""
    return (configuration is not None and configuration["provider"] != "baze"
            and _adapter(configuration) in ("meta", "vertex", "openai", "anthropic"))


async def request_move(model: str, prompt, on_summary, *, total_timeout=REQUEST_TIMEOUT_SECONDS,
                       configuration: RuntimeModel | None = None):
    try:
        runtime = configuration if configuration is not None else legacy_runtime(model)
        if not isinstance(runtime, dict) or runtime.get("id") != model:
            raise ProviderInterrupted("provider_unavailable")
        provider = runtime.get("provider")
        native_id = runtime.get("api_model_id")
        effort = runtime.get("reasoning_effort")
        if (not isinstance(provider, str) or not isinstance(native_id, str) or not isinstance(effort, str)
                or provider not in _ADAPTERS):
            raise ProviderInterrupted("provider_unavailable")
        key, endpoint, reason = provider_access(provider, native_id, effort)
        if reason is not None:
            raise ProviderInterrupted("provider_unavailable")
        options = {"key": key, "effort": effort, "total_timeout": total_timeout}
        if endpoint is not None:
            options["endpoint"] = endpoint
        adapter = _adapter(runtime)
        return await _ADAPTERS[adapter](native_id, prompt, on_summary, **options)
    finally:
        release_capacity()
