"""Anthropic (Claude) backend."""

from __future__ import annotations

import json
from typing import Any, Iterator

import anthropic

from .base import LLMProvider, Message, StreamChunk, ToolCall, ToolSpec


def _to_anthropic_messages(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "user":
            out.append({"role": "user", "content": [{"type": "text", "text": msg.content}]})
        elif msg.role == "assistant":
            blocks: list[dict[str, Any]] = []
            if msg.content:
                blocks.append({"type": "text", "text": msg.content})
            for tc in msg.tool_calls:
                blocks.append(
                    {"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments}
                )
            out.append({"role": "assistant", "content": blocks})
        elif msg.role == "tool":
            blocks = [
                {
                    "type": "tool_result",
                    "tool_use_id": tr.tool_call_id,
                    "content": tr.content,
                    "is_error": tr.is_error,
                }
                for tr in msg.tool_results
            ]
            out.append({"role": "user", "content": blocks})
    return out


def _to_anthropic_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
    return [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in tools
    ]


class AnthropicProvider(LLMProvider):
    def __init__(self, model: str, api_key: str | None):
        super().__init__(model, api_key)
        self._client = anthropic.Anthropic(api_key=api_key)

    def stream(
        self, system: str, messages: list[Message], tools: list[ToolSpec]
    ) -> Iterator[StreamChunk]:
        pending_json: dict[int, str] = {}
        pending_tool: dict[int, dict[str, Any]] = {}

        with self._client.messages.stream(
            model=self.model,
            max_tokens=4096,
            system=system,
            messages=_to_anthropic_messages(messages),
            tools=_to_anthropic_tools(tools) if tools else anthropic.NOT_GIVEN,
        ) as stream:
            for event in stream:
                etype = event.type
                if etype == "content_block_start":
                    block = event.content_block
                    if block.type == "tool_use":
                        pending_json[event.index] = ""
                        pending_tool[event.index] = {"id": block.id, "name": block.name}
                elif etype == "content_block_delta":
                    delta = event.delta
                    if delta.type == "text_delta":
                        yield StreamChunk(kind="text_delta", text=delta.text)
                    elif delta.type == "input_json_delta":
                        pending_json[event.index] = (
                            pending_json.get(event.index, "") + delta.partial_json
                        )
                elif etype == "content_block_stop":
                    if event.index in pending_tool:
                        raw = pending_json.get(event.index, "") or "{}"
                        try:
                            args = json.loads(raw)
                        except json.JSONDecodeError:
                            args = {}
                        meta = pending_tool[event.index]
                        yield StreamChunk(
                            kind="tool_call",
                            tool_call=ToolCall(id=meta["id"], name=meta["name"], arguments=args),
                        )
                elif etype == "message_delta":
                    usage = getattr(event, "usage", None)
                    if usage is not None:
                        yield StreamChunk(
                            kind="usage",
                            output_tokens=getattr(usage, "output_tokens", None),
                        )
                elif etype == "message_stop":
                    yield StreamChunk(kind="done")
