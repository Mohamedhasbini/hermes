"""Runtime configuration for hermes: provider selection, paths, API keys."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5",
    "openai": "gpt-5",
    "openrouter": "meta-llama/llama-3.1-70b-instruct",
}

PROVIDER_API_KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


@dataclass
class Config:
    provider: str
    model: str
    api_key: str | None
    home: Path
    workspace: Path

    @property
    def memory_db_path(self) -> Path:
        return self.home / "memory.sqlite3"

    @property
    def skills_dir(self) -> Path:
        return self.home / "skills"


def load_config() -> Config:
    provider = os.environ.get("HERMES_PROVIDER", "anthropic").strip().lower()
    if provider not in DEFAULT_MODELS:
        raise ValueError(
            f"Unknown HERMES_PROVIDER={provider!r}; expected one of {sorted(DEFAULT_MODELS)}"
        )

    model = os.environ.get("HERMES_MODEL") or DEFAULT_MODELS[provider]
    api_key = os.environ.get(PROVIDER_API_KEY_ENV[provider])

    home = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes")).expanduser()
    home.mkdir(parents=True, exist_ok=True)
    (home / "skills").mkdir(parents=True, exist_ok=True)

    workspace = Path(os.environ.get("HERMES_WORKSPACE") or Path.cwd()).expanduser().resolve()

    return Config(provider=provider, model=model, api_key=api_key, home=home, workspace=workspace)
