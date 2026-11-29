# /// script
# requires-python = ">=3.12"
# dependencies = ["mcp>=2.3,<3", "httpx2"]
# ///
"""An MCP client over streamable HTTP, written with the official MCP Python SDK.

It connects to a server, lists its tools, and calls some of them in one
session:

    uv run mcp_client.py [--header '<name>: <value>']... <url> [<tool> <json arguments>]...
    uv run mcp_client.py http://mcp-gateway.docker.internal/mcp sum '{"a": 2, "b": 3}'

It prints one JSON object per line — `{"server": …}`, `{"tools": [...]}`, one
`{"tool": …, "result": …}` per call, then `{"tools": [...]}` again when a call
was made, since a call may change the tools of the session — so that a program
can read what it saw. The MCP examples copy it into a sandbox and run it
there, against the MCP gateway the agents of the sandbox use: its requests go
through the HTTP proxy of the sandbox (`HTTP_PROXY`, unless `NO_PROXY` names
the host), as those of an agent do, and the proxy adds the credential of the
gateway on the way. A server that checks a bearer token of its own, as the
server of the host a mixin registers for an agent does, gets it in every
request with `--header`, as the agent sends the headers it registered, their
variables (`${NAME}`) expanded from the environment of the sandbox.

The session is the one of the SDK (`mcp.ClientSession` over
`streamable_http_client`): the initialize handshake, the session identifier,
the answers as JSON or as streams of server-sent events. The SDK is declared
above, as inline script metadata, with `httpx2`, its HTTP client, which the
client configures itself: `uv run`, which the kits of `sbx` hold,
installs it in a cache of the sandbox on first use, from the package index,
through the proxy of the sandbox.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

TIMEOUT = httpx2.Timeout(30.0, read=300.0)
"""How long a request may take: 30 seconds to connect and send, 5 minutes to read, as a
server may hold a stream of events open."""

USAGE = "usage: mcp_client.py [--header '<name>: <value>']... <url> [<tool> <json arguments>]..."
"""The command line of the client."""


async def session(url: str, headers: dict[str, str], calls: list[tuple[str, Any]]) -> None:
    """Opens a session with `url`, lists the tools, makes `calls`, and prints what it saw."""
    # The HTTP client of the session sends `headers` with every request, and goes through
    # the proxy the environment names, as the agents of the sandbox do.
    async with (
        httpx2.AsyncClient(headers=headers, timeout=TIMEOUT) as http,
        streamable_http_client(url, http_client=http) as (read, write),
        ClientSession(read, write) as client,
    ):
        initialized = await client.initialize()
        _print({"server": initialized.server_info.name})
        _print({"tools": [tool.name for tool in (await client.list_tools()).tools]})
        for tool, arguments in calls:
            result = await client.call_tool(tool, arguments)
            _print({"tool": tool, "result": result.model_dump(mode="json", by_alias=True)})
        if calls:
            _print({"tools": [tool.name for tool in (await client.list_tools()).tools]})


def main(argv: list[str]) -> int:
    """Runs the client on its command line, and returns its exit code."""
    # The SDK logs a warning for an event of a stream it does not use, such as the `prime` event
    # the gateway opens its streams with: errors only, so that the program reading the client
    # sees what failed, not that.
    logging.getLogger("mcp").setLevel(logging.ERROR)
    headers: dict[str, str] = {}
    while len(argv) >= 2 and argv[0] == "--header":
        name, colon, value = argv[1].partition(":")
        if not colon or not name.strip():
            print(f"not a header, <name>: <value>: {argv[1]!r}", file=sys.stderr)
            return 2
        # The agents expand the variables of the headers they registered at each request.
        headers[name.strip()] = os.path.expandvars(value.strip())
        argv = argv[2:]
    if not argv or len(argv[1:]) % 2:
        print(USAGE, file=sys.stderr)
        return 2
    url, pairs = argv[0], argv[1:]
    calls = []
    for tool, text in zip(pairs[::2], pairs[1::2], strict=True):
        arguments = json.loads(text)
        if not isinstance(arguments, dict):
            print(f"the arguments of {tool} are not a JSON object", file=sys.stderr)
            return 2
        calls.append((tool, arguments))
    try:
        asyncio.run(session(url, headers, calls))
    # Every failure of the session is reported alike: the program that runs the client reads
    # its exit code and its standard error. The SDK runs a session in task groups, which raise
    # their errors grouped: each is printed alone.
    except Exception as error:
        for failure in _failures(error):
            print(f"error: {failure}", file=sys.stderr)
        return 1
    return 0


def _failures(error: BaseException) -> list[BaseException]:
    """The errors `error` stands for: itself, or those of an exception group, flattened."""
    if isinstance(error, BaseExceptionGroup):
        return [failure for inner in error.exceptions for failure in _failures(inner)]
    return [error]


def _print(line: dict[str, Any]) -> None:
    """Prints one line of what the client saw, as compact JSON."""
    print(json.dumps(line, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
