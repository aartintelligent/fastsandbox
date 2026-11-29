"""A sandbox created with a fixed set of MCP servers, as `sbx create --static-mcp` does.

The MCP gateway of a sandbox serves the MCP servers registered on the host that are loaded for
it. By default the gateway is dynamic: the sandbox itself can find and load any registered
server, through the tools `mcp-find` and `mcp-add` of its gateway (see the `mcp-dynamic`
example). A runner that must decide which tools an agent gets creates the sandbox with a static
set instead.

The example checks its own script against the MCP policy of the daemon, registers it as a
local MCP server (`sbx mcp add --command`), then creates a shell sandbox whose creation request
names it as the static MCP set (`CreateRequest.with_static_mcp_servers`): the gateway serves it
from the start, without a load. The MCP client inside the sandbox lists the tools and calls
`host_time`.

A static gateway offers neither `mcp-find` nor `mcp-add`: the sandbox cannot load other servers
by itself. The program keeps that power: the daemon still unloads and loads servers of a static
set through the socket, and the example shows the listing after each.

What it measured on `sbx` v0.54.0, as the `mcp-static` example of `docker-sandbox` did: a
static gateway offers only `mcp-exec` and `code-mode` besides the tools of its servers, so a
runner that must fix the MCP servers of a sandbox creates it with a static set.

It needs the `sbx` CLI on the `PATH`, which registers the server, and the MCP SDK of the
`examples` dependency group, which `uv run` installs. It leaves nothing behind: the sandbox is
deleted and the registration removed with `sbx mcp rm` when the example ends, on an error or
Ctrl-C too.

Run it with:

    just example mcp-static
"""

from __future__ import annotations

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


async def main() -> None:
    """Creates a sandbox whose gateway serves a fixed set of servers, and calls one from inside."""
    # 1. Connect to the daemon of the current user.
    # `fastsandbox.connect` finds the socket of `sandboxd` and checks that the daemon speaks an
    # API version this release of the library was audited on, before anything else is sent.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})")

    # 2. Get the package of the shell kit.
    # The daemon creates a sandbox from a kit package, which it cannot resolve by itself:
    # `client.package` forges it from the published image of the kit, without the `sbx` CLI,
    # and the kit cache of the client keeps it for the run. The daemon pulls the image once;
    # later runs take a few seconds.
    package = await client.package("shell")
    print("the package of the shell kit is ready")

    # 3. Check the MCP server against the MCP policy of the daemon.
    # The server is this very script, started by `sbx` with `SERVER_COMMAND`. The daemon holds
    # an MCP policy that decides which servers may be registered, by their name and their
    # command or URL: `check_registration` asks it, and registers nothing.
    name = fastsandbox.unique_name("example-mcp-static")
    server = f"{name}-tools"
    check = await client.mcp.check_registration(McpServerCheck.local(server, SERVER_COMMAND))
    if not check.allowed:
        raise SystemExit(f"error: the MCP policy of the daemon refuses the server {server}")
    print(f"the MCP policy of the daemon allows the local server {server}")

    # 4. Register the server on the host with `sbx mcp add --command`.
    # A registration belongs to the host, not to a sandbox: `sbx` keeps it for every sandbox of
    # the user, and a gateway starts the command when it serves the server. Registrations are
    # made with the `sbx` CLI: `mcp.registered` runs `sbx mcp add` (after the same check
    # against the policy), and `sbx mcp rm` when its block ends, whatever ends it, so that the
    # example leaves no registration behind.
    async with mcp.registered(server, SERVER_COMMAND):
        # 5. Create a shell sandbox whose gateway serves this server, and only this one.
        # `package.request` is the creation request the kit makes, and
        # `with_static_mcp_servers` fixes the set of servers of its gateway, as
        # `sbx create --static-mcp` does: the gateway serves them from the start. The request
        # goes with the package, whose images are loaded into the daemon before the creation.
        # `client.create`, used as an async context manager, deletes the sandbox when the block
        # ends; `sandbox.running()` holds a session, without which the daemon stops the
        # sandbox.
        request = package.request(name).with_static_mcp_servers(server)
        async with (
            client.create(name, kit=package, request=request) as sandbox,
            sandbox.running(),
        ):
            print(f"sandbox {sandbox.name} created with the static MCP set [{server!r}]")

            # 6. Copy an MCP client into the sandbox, and read its gateway.
            # The gateway answers inside the sandbox only, so the example calls it from there,
            # as the agent of the sandbox would: `mcp.SandboxClient` copies
            # `common/programs/mcp_client.py`, the client of the official MCP Python SDK, into
            # the sandbox, and runs it there with the `uv run` of the shell kit, which installs
            # the SDK on first use. `mcp_gateway`
            # says whether the set of servers is static, and which servers are loaded.
            mcp_client = await mcp.SandboxClient.install(sandbox)
            gateway = await sandbox.mcp_gateway()
            print(
                f"gateway {gateway.state or '?'}: servers {gateway.servers}, "
                f"static {gateway.static_servers}"
            )
            if not gateway.url:
                raise SystemExit("error: the gateway has no URL")
            url = gateway.url

            # 7. List the tools, without loading anything.
            # The static set is served from the creation: no `load_mcp_server` is needed. Nor
            # does the gateway offer `mcp-find` or `mcp-add`, the tools with which a sandbox
            # finds and loads other servers by itself: the agent gets these tools, no others.
            listing = await mcp_client.list_tools(url)
            print(f"without any load, the gateway lists {listing.tools}")
            if listing.tool("mcp-add") is not None or listing.tool("mcp-find") is not None:
                raise SystemExit("error: a static gateway offers mcp-add or mcp-find")
            print("no mcp-find nor mcp-add: the sandbox cannot load servers by itself")

            # 8. Call `host_time`, a tool of the server.
            # The server runs on the host: the time it answers is the clock of the host, reached
            # from inside the sandbox through its gateway.
            host_time = listing.tool("host_time")
            if host_time is None:
                raise SystemExit("error: the gateway lists no host_time tool")
            answer = await mcp_client.call(url, host_time, {})
            print(f"{host_time}() = {answer}")

            # 9. Unload the server through the socket, then load it again.
            # What the sandbox cannot do, the program still can: the daemon unloads and loads
            # the servers of a static set through the socket, and the listing follows. Each
            # listing opens a new session of the client, which sees the set as it is now.
            await sandbox.unload_mcp_server(server)
            listing = await mcp_client.list_tools(url)
            print(f"unloaded from the static set: {listing.tools}")
            await sandbox.load_mcp_server(server)
            listing = await mcp_client.list_tools(url)
            print(f"loaded again: {listing.tools}")


if __name__ == "__main__":
    # `sbx` starts this same script with `mcp-serve` as the MCP server of step 4: it then serves
    # the tools on its standard input and output, and runs nothing else.
    if not mcp.serve_if_requested():
        # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
        # `async with` blocks above delete the sandbox and remove the registration on the way
        # out.
        fastsandbox.run(main())
