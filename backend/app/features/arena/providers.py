"""Policy-gated dispatch to stateless provider adapters."""
from functools import partial

from .provider_adapters import anthropic, chat_completions, google, openai
from .provider_adapters.common import (REQUEST_TIMEOUT_SECONDS, OutputBudgetExceeded,
                                       ProviderInterrupted, ProviderResult)
from .provider_adapters.session import release_capacity, wait_for_capacity, worker_session
from .provider_policy import RuntimeModel, baze_adapter, legacy_runtime, provider_access

_ADAPTERS = {"openai": openai.request_move, "anthropic": anthropic.request_move,
             "google": google.request_move, "vertex": google.request_move,
             "baze": partial(chat_completions.request_move, provider="baze"),
             **{provider: partial(chat_completions.request_move, provider=provider)
                for provider in chat_completions.ENDPOINTS}}


def _adapter(runtime: RuntimeModel) -> str:
    provider = runtime["provider"]
    return baze_adapter(runtime["api_model_id"]) if provider == "baze" else provider


def requests_public_summary(configuration: RuntimeModel) -> bool:
    return _adapter(configuration) in ("openai", "google", "vertex")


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
