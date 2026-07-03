"""OpenAI-compatible backend, shared by the `openai` and `openrouter` providers.

OpenRouter speaks the OpenAI chat-completions wire format, so both providers
reuse this client with only the base_url (and optional extra headers) differing.
"""

from __future__ import annotations

import json
from typing import Any, Iterator

from openai import OpenAI

from .base import LLMProvider, Message, StreamChunk, ToolCall, ToolSpec

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def _to_openai_messages(system: str, messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for msg in messages:
        if msg.role == "user":
            out.append({"role": "user", "content": msg.content})
        elif msg.role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": msg.content or None}
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                    }
                    for tc in msg.tool_calls
                ]
            out.append(entry)
        elif msg.role == "tool":
            for tr in msg.tool_results:
                out.append(
                    {"role": "tool", "tool_call_id": tr.tool_call_id, "content": tr.content}
                )
    return out


def _to_openai_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.input_schema,
            },
        }
        for t in tools
    ]


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        model: str,
        api_key: str | None,
        base_url: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ):
        super().__init__(model, api_key)
        self._client = OpenAI(api_key=api_key, base_url=base_url)
        self._extra_headers = extra_headers or {}

    def stream(
        self, system: str, messages: list[Message], tools: list[ToolSpec]
    ) -> Iterator[StreamChunk]:
        pending_tools: dict[int, dict[str, Any]] = {}

        response = self._client.chat.completions.create(
            model=self.model,
            messages=_to_openai_messages(system, messages),
            tools=_to_openai_tools(tools) if tools else None,
            stream=True,
            stream_options={"include_usage": True},
            extra_headers=self._extra_headers or None,
        )

        for chunk in response:
            usage = getattr(chunk, "usage", None)
            if usage is not None:
                yield StreamChunk(
                    kind="usage",
                    input_tokens=usage.prompt_tokens,
                    output_tokens=usage.completion_tokens,
                )
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                yield StreamChunk(kind="text_delta", text=delta.content)
            if delta.tool_calls:
                for tc_delta in delta.tool_calls:
                    slot = pending_tools.setdefault(
                        tc_delta.index, {"id": None, "name": "", "arguments": ""}
                    )
                    if tc_delta.id:
                        slot["id"] = tc_delta.id
                    if tc_delta.function and tc_delta.function.name:
                        slot["name"] += tc_delta.function.name
                    if tc_delta.function and tc_delta.function.arguments:
                        slot["arguments"] += tc_delta.function.arguments

        for slot in pending_tools.values():
            try:
                args = json.loads(slot["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            yield StreamChunk(
                kind="tool_call",
                tool_call=ToolCall(id=slot["id"], name=slot["name"], arguments=args),
            )

        yield StreamChunk(kind="done")


class OpenAIProvider(OpenAICompatibleProvider):
    def __init__(self, model: str, api_key: str | None):
        super().__init__(model, api_key)


class OpenRouterProvider(OpenAICompatibleProvider):
    def __init__(self, model: str, api_key: str | None):
        super().__init__(
            model,
            api_key,
            base_url=OPENROUTER_BASE_URL,
            extra_headers={"HTTP-Referer": "https://github.com/", "X-Title": "hermes-agent-mvp"},
        )
