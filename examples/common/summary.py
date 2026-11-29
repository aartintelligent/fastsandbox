"""The events an agent writes on its standard output, summarized for the terminal.

An agent run without a terminal writes one JSON event per line, or text: this module turns each
line into one readable line. It is presentation alone, no use of the library: the automation
examples read the output of the agent with `Sandbox.attach` themselves.
"""

from __future__ import annotations

import json
from typing import Any

__all__ = ["SUMMARY_CHARS", "summarize"]

SUMMARY_CHARS = 300
"""How many characters of an event a summary keeps."""


def summarize(line: bytes) -> str | None:
    """One line summarizing a JSON event of an agent, or the line itself when it is not JSON.

    The fields read are those the agents document for their streamed output:
    `type` and `subtype`, a `message` with content blocks of `text` or
    `tool_use`, an `item` with a `text`, and the final `result`.

    Returns:
        The summary with its newline, or `None` for an empty line.
    """
    text = line.decode(errors="replace").strip()
    if not text:
        return None
    try:
        event: Any = json.loads(text)
    except ValueError:
        return f"{text}\n"
    if not isinstance(event, dict):
        return f"{text}\n"
    parts: list[str] = []
    if isinstance(subtype := event.get("subtype"), str):
        parts.append(subtype)
    message = event.get("message")
    blocks = message.get("content") if isinstance(message, dict) else None
    for block in blocks if isinstance(blocks, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
        elif block.get("type") == "tool_use":
            parts.append(f"tool {block.get('name', '?')}")
    item = event.get("item")
    for value in (
        item.get("text") if isinstance(item, dict) else None,
        event.get("text"),
        event.get("result"),
    ):
        if isinstance(value, str):
            parts.append(value)
    kind = event.get("type") if isinstance(event.get("type"), str) else "event"
    summary = " \N{MIDDLE DOT} ".join(parts).replace("\n", " ")[:SUMMARY_CHARS]
    return f"[{kind}] {summary}\n"
