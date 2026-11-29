"""An MCP server added from inside a sandbox, through the tools of its gateway, as an agent can.

Besides the tools of its servers, the MCP gateway of a sandbox offers tools of its own:
`mcp-find` searches the servers registered on the host, `mcp-add` loads one into the gateway,
`mcp-exec` calls a tool by name. A gateway is dynamic by default: the sandbox, and so its agent,
can load by itself any server registered on the host. The example shows it, so that a runner
knows what it gives an agent; a sandbox created with a static MCP set offers neither `mcp-find`
nor `mcp-add` (see the `mcp-static` example).

The example registers a remote MCP server on the host, after checking it against the MCP policy
of the daemon: the HTTP server of the examples, with a dummy token stored as an `sbx` secret,
which the gateway sends in a header. It does not load it into the gateway. The MCP client inside
the sandbox then finds it, adds it and calls its tools, in one session.

The addition outlives the session: the daemon lists the server among those of the gateway, and
the next session still offers its tools, until the program unloads it through the socket.

What it measured on `sbx` v0.54.0, as the `mcp-dynamic` example of `docker-sandbox` did:

- Tools are not prefixed by server: `mcp-add` refuses a server whose tool
  names are already taken.
- A server added from inside with `mcp-add` stays loaded: the socket lists it
  among the `servers` of the gateway, and later sessions offer it, until the
  program unloads it.

It needs the `sbx` CLI on the `PATH`, which stores the secret and registers the server, and the
MCP SDK of the `examples` dependency group, which `uv run` installs. It uses a dummy token only,
drawn for the run, and leaves nothing behind: the sandbox is deleted, the registration removed
with `sbx mcp rm`, and the secret and its endpoint binding with `sbx secret rm`, when the
example ends, on an error or Ctrl-C too.

Run it with:

    just example mcp-dynamic
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import fastsandbox
from common import mcp
from fastsandbox.models import McpServerCheck

if TYPE_CHECKING:
    from fastsandbox import Sandbox

PLACEHOLDER = "token"
"""The placeholder of the token in the header of the server, written `${token}`."""

HEADER = f"Authorization: Bearer ${{{PLACEHOLDER}}}"
"""The header the gateway sends the server, `${token}` filled from the secret of the host."""


async def main() -> None:
    """Registers a server on the host, then lets the sandbox load it through its gateway."""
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

    # 3. Serve the tools of the examples over HTTP, for one bearer token.
    # `mcp.HttpServer` serves `sum`, `echo` and `host_time` over streamable HTTP on a free
    # loopback port of the host, and answers `401 Unauthorized` to every request that does not
    # carry `Authorization: Bearer <token>`. The token is a dummy value, drawn for this run.
    # The server stops when its block ends.
    name = fastsandbox.unique_name("example-mcp-dynamic")
    server = f"{name}-remote"
    token = mcp.dummy_token()
    async with mcp.HttpServer(token) as http:
        print(f"MCP server listening on {http.url}")

        # 4. Check the remote server against the MCP policy of the daemon.
        # The daemon holds an MCP policy that decides which servers may be registered; a remote
        # server is checked by its name and its URL (`McpServerCheck.remote`), and
        # `check_registration` registers nothing.
        check = await client.mcp.check_registration(McpServerCheck.remote(server, http.url))
        if not check.allowed:
            raise SystemExit(f"error: the MCP policy of the daemon refuses the server {server}")
        print(f"the MCP policy of the daemon allows the remote server {server}")

        async with (
            # 5. Store the token as the secret `mcp:<server>:token` of `sbx`.
            # The gateway fills the placeholder `${token}` of the header of the server from
            # this secret of the host, so the sandbox never holds the token (the `mcp-remote`
            # example shows it). It is stored before the registration, since `sbx mcp add`
            # probes the server. `mcp.stored_secret` runs `sbx secret set`, then `sbx secret rm`
            # when the block ends, whatever ends it, for the secret and for the endpoint binding
            # the first connection adds: no dummy secret is left behind.
            mcp.stored_secret(server, PLACEHOLDER, token),
            # 6. Register the server on the host, without loading it into any gateway.
            # A registration belongs to the host, for every sandbox of the user: `sbx mcp add
            # --url … --header` registers the header with its placeholder, and
            # `--skip-ssrf-check` lets `sbx` take a loopback URL, which the example trusts
            # since it serves it. The program loads nothing: the sandbox does it, at step 9.
            # `mcp.registered_remote` runs `sbx mcp add` (after the same check against the
            # policy), then `sbx mcp rm` when the block ends.
            mcp.registered_remote(server, http.url, [HEADER]),
            # 7. Create a shell sandbox, and keep it running.
            # The sandbox is created without any MCP option: its gateway is dynamic, and empty.
            # `client.create`, used as an async context manager, deletes the sandbox, with its
            # gateway and the server it added, when the block ends; `sandbox.running()` holds a
            # session, without which the daemon stops the sandbox. The context managers end in
            # reverse order: the sandbox, the registration, the secret, then, with the outer
            # block, the server.
            client.create(name, kit=package) as sandbox,
            sandbox.running(),
        ):
            print(f"sandbox {sandbox.name} created and running")
            await add_from_inside(sandbox, http, server)


async def add_from_inside(sandbox: Sandbox, http: mcp.HttpServer, server: str) -> None:
    """Steps 8 to 11: the sandbox finds `server`, loads it into its gateway and calls it.

    `http` is the server, which counts the requests carrying its token.
    """
    # 8. Copy an MCP client into the sandbox, and read its gateway.
    # The gateway answers inside the sandbox only, so the example calls it from there, as the
    # agent of the sandbox would: `mcp.SandboxClient` copies `common/programs/mcp_client.py`,
    # the client of the official MCP Python SDK, into the sandbox, and runs it there with
    # `uv run`, which installs the SDK on first use. No server is loaded yet.
    mcp_client = await mcp.SandboxClient.install(sandbox)
    gateway = await sandbox.mcp_gateway()
    print(f"servers loaded by the daemon: {gateway.servers}")
    if not gateway.url:
        raise SystemExit("error: the gateway has no URL")
    url = gateway.url

    # 9. Find the server, add it and call its tools, from inside, in one session.
    # `mcp-find` searches the servers registered on the host, `mcp-add` loads one into the
    # gateway, and the tools of the server are offered at once, in the same session: `sum`
    # is called by its name, `echo` through `mcp-exec`, which calls a tool by name.
    session = await mcp_client.session(
        url,
        [
            ("mcp-find", {"query": server}),
            ("mcp-add", {"name": server}),
            ("sum", {"a": 2, "b": 3}),
            ("mcp-exec", {"name": "echo", "arguments": {"text": "added from inside"}}),
        ],
    )
    print(f"the session opens with {session.tools}")
    if len(session.calls) != 4:
        raise SystemExit(f"error: the client answered {len(session.calls)} calls out of 4")
    found, added, total, echoed = (call.text_or_raise() for call in session.calls)
    print(f"mcp-find {server}: {names(found)}")
    print(f"mcp-add {server}: {added.strip()}")
    print(f"sum(2, 3) = {total}")
    print(f"mcp-exec echo: {echoed}")
    print(f"the session then offers {session.tools_after}")
    if total != "5":
        raise SystemExit(f"error: the added server answered {total}, not 5")
    print(f"the gateway reached the server with the token {http.authorized} times")

    # 10. See that the addition outlives the session.
    # What `mcp-add` loaded is loaded for the sandbox, not for the session: the daemon lists the
    # server among those of the gateway, and a new session offers its tools.
    gateway = await sandbox.mcp_gateway()
    print(f"servers loaded by the daemon: {gateway.servers}")
    if server not in gateway.servers:
        raise SystemExit("error: the daemon does not list the server added from inside")
    following = await mcp_client.list_tools(url)
    print(f"a new session offers {following.tools}")

    # 11. Unload the server through the socket.
    # The program keeps the last word: `unload_mcp_server` takes the server out of the gateway,
    # and the next session no longer offers its tools.
    await sandbox.unload_mcp_server(server)
    following = await mcp_client.list_tools(url)
    print(f"unloaded through the socket: a new session offers {following.tools}")
    if following.tool("sum") is not None:
        raise SystemExit("error: the server is still offered")


def names(found: str) -> str:
    """The names in the answer of `mcp-find`, a JSON list of `{name, type}`.

    The answer itself when it is not one.
    """
    try:
        servers = json.loads(found)
    except ValueError:
        return found.strip()
    if not isinstance(servers, list):
        return found.strip()
    return str([entry["name"] for entry in servers if isinstance(entry, dict) and "name" in entry])


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above delete the sandbox, remove the registration and the secret, and
    # stop the server on the way out.
    fastsandbox.run(main())
