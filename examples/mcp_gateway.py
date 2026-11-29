"""An MCP server loaded into the gateway of a sandbox, then called from inside, as its agent would.

Every sandbox has an MCP gateway: one endpoint inside the sandbox,
`http://mcp-gateway.docker.internal/mcp`, behind which the daemon serves the MCP servers loaded
for that sandbox. The servers are registered on the host, once for every sandbox of the user,
with the `sbx` CLI (`sbx mcp add`); a program then loads one into the gateway of a sandbox, and
unloads it, through the socket. That is how the tools of the host reach an agent that runs in a
sandbox, without the sandbox running the server itself.

The example checks its own script against the MCP policy of the daemon
(`client.mcp.check_registration`), registers it as a local MCP server (`sbx mcp add
--command`), loads it into the gateway of a shell sandbox, and runs the MCP client of
`common/programs/mcp_client.py` inside the sandbox: through the gateway it lists the tools and
calls `sum`. It then shows that the port of the gateway on the host refuses a request that does
not come through the proxy of the sandbox, and what the client lists once the server is
unloaded.

What it measured on `sbx` v0.54.0, as the `mcp-gateway` example of `docker-sandbox` did:

- The gateway answers inside the sandbox only: its port on the host answers
  `401 Unauthorized`, since the proxy of the sandbox adds the credential.
- Besides the tools of its servers, a gateway offers `mcp-find`, `mcp-add`,
  `mcp-config-set`, `mcp-exec` and `code-mode`. Tools are not prefixed by
  server.

It needs the `sbx` CLI on the `PATH`, which registers the server, and the MCP SDK of the
`examples` dependency group, which `uv run` installs. It leaves nothing behind: the sandbox is
deleted and the registration removed with `sbx mcp rm` when the example ends, on an error or
Ctrl-C too.

Run it with:

    just example mcp-gateway
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import fastsandbox
from common import mcp
from fastsandbox.models import McpServerCheck

SERVER_COMMAND = [sys.executable, str(Path(__file__).resolve()), mcp.SERVE_ARG]
"""The command with which `sbx` starts this script as the MCP server of the examples.

The Python of this run, whose environment holds the MCP SDK, then the script and `mcp-serve`,
with which it serves the tools on its standard input and output (see the end of the file).
"""

PING = b'{"jsonrpc":"2.0","id":1,"method":"ping"}'
"""An MCP request any server answers, sent to the gateway from the host."""


async def main() -> None:
    """Registers an MCP server, loads it into the gateway of a sandbox, and calls it from inside."""
    # 1. Connect to the daemon of the current user.
    # `fastsandbox.connect` finds the socket of `sandboxd` and checks that the daemon speaks an
    # API version this release of the library was audited on, before anything else is sent.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})")

    # 2. Ask the daemon which MCP gateway serves its sandboxes.
    # The daemon runs the gateway of every sandbox itself (`local`), unless its settings name a
    # remote one; `gateway_mode` says which, and why.
    mode = await client.mcp.gateway_mode()
    print(f"MCP gateway of the daemon: {mode.decision}")

    # 3. Get the package of the shell kit.
    # The daemon creates a sandbox from a kit package, which it cannot resolve by itself:
    # `client.package` forges it from the published image of the kit, without the `sbx` CLI,
    # and the kit cache of the client keeps it for the run. The daemon pulls the image once;
    # later runs take a few seconds.
    package = await client.package("shell")
    print("the package of the shell kit is ready")

    # 4. Check the MCP server against the MCP policy of the daemon.
    # The server is this very script, started by `sbx` with `SERVER_COMMAND`. The daemon holds
    # an MCP policy that decides which servers may be registered, by their name and their
    # command or URL: `check_registration` asks it, and registers nothing.
    name = fastsandbox.unique_name("example-mcp-gateway")
    server = f"{name}-tools"
    check = await client.mcp.check_registration(McpServerCheck.local(server, SERVER_COMMAND))
    if not check.allowed:
        raise SystemExit(f"error: the MCP policy of the daemon refuses the server {server}")
    print(f"the MCP policy of the daemon allows the local server {server}")

    async with (
        # 5. Register the server on the host with `sbx mcp add --command`.
        # A registration belongs to the host, not to a sandbox: `sbx` keeps it for every
        # sandbox of the user, and a gateway starts the command when it loads the server.
        # Registrations are made with the `sbx` CLI: `mcp.registered` runs `sbx mcp add`
        # (after the same check against the policy), and `sbx mcp rm` when the block ends,
        # whatever ends it, so that the example leaves no registration behind.
        mcp.registered(server, SERVER_COMMAND),
        # 6. Create a shell sandbox, and keep it running.
        # A shell sandbox has a gateway as any other: the daemon gives one to every sandbox,
        # empty until a server is loaded. `client.create`, used as an async context manager,
        # deletes the sandbox, and its gateway with it, when the block ends;
        # `sandbox.running()` holds a session, without which the daemon stops the sandbox. The
        # context managers end in reverse order: the sandbox goes first, then the
        # registration.
        client.create(name, kit=package) as sandbox,
        sandbox.running(),
    ):
        print(f"sandbox {sandbox.name} created and running")

        # 7. Copy an MCP client into the sandbox.
        # The gateway answers inside the sandbox only, so the example calls it from there, as
        # the agent of the sandbox would: `mcp.SandboxClient` copies
        # `common/programs/mcp_client.py`, the client of the official MCP Python SDK, into the
        # sandbox, and runs it there with the `uv run` of the shell kit, which installs the SDK
        # on first use.
        mcp_client = await mcp.SandboxClient.install(sandbox)

        # 8. Load the server into the gateway of the sandbox.
        # A registered server reaches no sandbox until a gateway loads it: `load_mcp_server`
        # loads it into the gateway of this sandbox alone, and the daemon starts the registered
        # command on the host and relays its tools. `mcp_gateway` then reads the gateway: its
        # state, its URL inside the sandbox, its port on the host, whether its set of servers
        # is static, and the servers loaded.
        await sandbox.load_mcp_server(server)
        gateway = await sandbox.mcp_gateway()
        print(
            f"gateway {gateway.state or '?'}: servers {gateway.servers}, "
            f"static {gateway.static_servers}"
        )
        if not gateway.url:
            raise SystemExit("error: the gateway has no URL")
        url = gateway.url

        # 9. List the tools through the gateway, then call `sum`.
        # Besides the tools of its servers, the gateway offers tools of its own (`mcp-find`,
        # `mcp-add`, `mcp-exec`…). It does not prefix the tools of a server with its name, and
        # `listing.tool("sum")` would find a prefixed one all the same.
        listing = await mcp_client.list_tools(url)
        print(f"{url} ({listing.server}) lists {listing.tools}")
        sum_tool = listing.tool("sum")
        if sum_tool is None:
            raise SystemExit("error: the gateway lists no sum tool")
        answer = await mcp_client.call(url, sum_tool, {"a": 2, "b": 3})
        print(f"{sum_tool}(2, 3) = {answer}")
        if answer != "5":
            raise SystemExit(f"error: the server answered {answer}, not 5")

        # 10. Send an MCP request to the port of the gateway on the host, without the proxy.
        # The gateway listens on a port of the host, yet it serves only the requests the proxy
        # of the sandbox forwards, which carry the credential of the gateway the proxy adds:
        # any other process of the host is answered `401 Unauthorized`.
        if gateway.port is not None:
            status = await status_line(gateway.port)
            print(f"from the host, port {gateway.port} of the gateway answers: {status}")

        # 11. Unload the server, and list the tools again.
        # `unload_mcp_server` takes the server out of the gateway of this sandbox; its
        # registration on the host stays until the block ends.
        await sandbox.unload_mcp_server(server)
        listing = await mcp_client.list_tools(url)
        print(f"once {server} is unloaded, the gateway lists {listing.tools}")


async def status_line(port: int) -> str:
    """The status line of the answer to an MCP request sent straight to `port` on the host.

    The request does not go through the proxy of a sandbox, which is what adds the credential
    of the gateway.
    """
    request = (
        f"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
        f"Accept: application/json, text/event-stream\r\nContent-Length: {len(PING)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode() + PING
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(request)
        await writer.drain()
        answer = await reader.read()
    finally:
        writer.close()
        await writer.wait_closed()
    return answer.decode(errors="replace").partition("\r\n")[0]


if __name__ == "__main__":
    # `sbx` starts this same script with `mcp-serve` as the MCP server of step 5: it then serves
    # the tools on its standard input and output, and runs nothing else.
    if not mcp.serve_if_requested():
        # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
        # `async with` block above deletes the sandbox and removes the registration on the way
        # out.
        fastsandbox.run(main())
