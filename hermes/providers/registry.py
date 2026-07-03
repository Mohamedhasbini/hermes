from __future__ import annotations

from hermes.config import Config

from .anthropic_provider import AnthropicProvider
from .base import LLMProvider
from .openai_compatible import OpenAIProvider, OpenRouterProvider

_PROVIDERS: dict[str, type[LLMProvider]] = {
    "anthropic": AnthropicProvider,
    "openai": OpenAIProvider,
    "openrouter": OpenRouterProvider,
}


def get_provider(config: Config) -> LLMProvider:
    try:
        cls = _PROVIDERS[config.provider]
    except KeyError as exc:
        raise ValueError(f"Unknown provider {config.provider!r}") from exc
    if not config.api_key:
        raise ValueError(
            f"No API key set for provider {config.provider!r}. "
            f"Set it in .env or the environment."
        )
    return cls(model=config.model, api_key=config.api_key)
