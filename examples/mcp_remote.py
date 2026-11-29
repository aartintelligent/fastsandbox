"""A remote MCP server reached from a sandbox with a credential it never sees, then rotated.

A remote MCP server, one reached at a URL, often takes an API key in a header. Registered on
the host with a placeholder in that header, `${token}`, the key itself is stored as an `sbx`
secret, and the MCP gateway of the sandbox fills the header each time it connects to the
server: the server sees the key, while the agent of the sandbox, and anything it runs, never
holds it.

The example serves the MCP tools over streamable HTTP on a loopback port of the host, to
requests carrying a bearer token only, and:

1. checks the server against the MCP policy of the daemon (`client.mcp.check_registration`);
2. stores a dummy token as the `sbx` secret `mcp:<server>:token`, before the registration,
   since `sbx mcp add` probes the server;
3. registers the server with `sbx mcp add --url … --header 'Authorization: Bearer ${token}'`,
   and loads it into the gateway of a shell sandbox;
4. calls `echo` with the MCP client inside the sandbox: the gateway fills the header from the
   secret store of the host, so the server sees the token while the sandbox never holds it,
   which the example checks;
5. rotates the token on the server, shows the gateway refused with the old secret, stores the
   new one, and shows what the gateway needs to use it.

What it measured on `sbx` v0.54.0, as the `mcp-remote` example of `docker-sandbox` did:

- `sbx mcp add --url` probes the server: one that answers `401` without OAuth
  metadata is refused, so a header secret is stored before the registration.
  The first connection adds a `mcp:<server>:<placeholder>:endpoint` entry
  that binds the secret to the URL and outlives it; the example removes both.
- A gateway fills the header when it connects to the server and keeps that
  connection: a rotated secret is used once the server is unloaded and loaded
  again.

It needs the `sbx` CLI on the `PATH`, which stores the secret and registers the server, and the
MCP SDK of the `examples` dependency group, which `uv run` installs. It uses dummy tokens only,
drawn for the run, and leaves nothing behind: the sandbox is deleted, the registration removed
with `sbx mcp rm`, and the secret and its endpoint binding with `sbx secret rm`, when the
example ends, on an error or Ctrl-C too.

Run it with:

    just example mcp-remote
"""

from __future__ import annotations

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
    """Calls a remote MCP server from a sandbox with a secret of the host, then rotates it."""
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
    # carry `Authorization: Bearer <token>`: it stands for a remote server that takes an API
    # key. The token is a dummy value, drawn for this run. The server stops when its block
    # ends.
    name = fastsandbox.unique_name("example-mcp-remote")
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
            # The secret lives in the store of `sbx`, on the host, and fills the placeholder
            # `${token}` of the header of the server. It is stored before the registration,
            # since `sbx mcp add` probes the server and refuses one that answers `401` without
            # OAuth metadata. `mcp.stored_secret` runs `sbx secret set`, then `sbx secret rm`
            # when the block ends, whatever ends it, for the secret and for the
            # `mcp:<server>:token:endpoint` entry the first connection adds to bind the secret
            # to the URL of the server, which would outlive it: no dummy secret is left behind.
            mcp.stored_secret(server, PLACEHOLDER, token),
            # 6. Register the server on the host with `sbx mcp add --url … --header`.
            # A registration belongs to the host, for every sandbox of the user. The header is
            # registered with its placeholder, never with the token; `--skip-ssrf-check` lets
            # `sbx` take a loopback URL, which the example trusts since it serves it. Like the
            # secret, the registration is undone when the block ends: `mcp.registered_remote`
            # runs `sbx mcp add` (after the same check against the policy), then `sbx mcp rm`.
            mcp.registered_remote(server, http.url, [HEADER]),
            # 7. Create a shell sandbox, and keep it running.
            # `client.create`, used as an async context manager, deletes the sandbox when the
            # block ends; `sandbox.running()` holds a session, without which the daemon stops
            # the sandbox. The context managers end in reverse order: the sandbox, the
            # registration, the secret, then, with the outer block, the server.
            client.create(name, kit=package) as sandbox,
            sandbox.running(),
        ):
            print(f"sandbox {sandbox.name} created and running")
            await call_and_rotate(sandbox, http, server, token)


async def call_and_rotate(sandbox: Sandbox, http: mcp.HttpServer, server: str, token: str) -> None:
    """Steps 8 to 12: calls `server` from inside `sandbox`, then rotates its token.

    `http` is the server, which counts the requests carrying its token and those it refuses;
    `token` is the one stored as the secret of the host.
    """
    # 8. Copy an MCP client into the sandbox, and load the server into its gateway.
    # The gateway answers inside the sandbox only, so the example calls it from there, as the
    # agent of the sandbox would: `mcp.SandboxClient` copies `common/programs/mcp_client.py`,
    # the client of the official MCP Python SDK, into the sandbox, and runs it there with
    # `uv run`, which installs the SDK on first use. `load_mcp_server` loads the registered
    # server into the gateway of this sandbox.
    mcp_client = await mcp.SandboxClient.install(sandbox)
    gateway = await sandbox.mcp_gateway()
    if not gateway.url:
        raise SystemExit("error: the gateway has no URL")
    url = gateway.url
    await sandbox.load_mcp_server(server)

    # 9. Call `echo` from inside the sandbox.
    # The gateway connects to the server with the header of the registration, its placeholder
    # filled from the secret of the host: the server accepts the requests, which it counts.
    session = await mcp_client.list_tools(url)
    print(f"the gateway lists {session.tools}")
    print(f"echo answered: {await echo(mcp_client, url)}")
    print(f"the server accepted {http.authorized} requests carrying the token")
    if http.authorized == 0:
        raise SystemExit("error: no request carried the token")

    # 10. Check that the token is nowhere in the sandbox.
    # The token went from the store of the host to the gateway, and from the gateway to the
    # server: the environment of the sandbox does not hold it.
    await ensure_absent(sandbox, token)

    # 11. Rotate the token on the server.
    # The server now takes a new token, and the secret of the host still holds the old one: the
    # gateway is refused. A call that fails here is what the example shows, so its error is
    # printed rather than raised.
    rotated = mcp.dummy_token()
    http.rotate_token(rotated)
    refused = http.refused
    try:
        answer = await echo(mcp_client, url)
        print(f"token rotated on the server, echo still answers: {answer}")
    except Exception as error:
        print(f"token rotated on the server, the old secret fails: {error}")
    print(f"the server refused {http.refused - refused} requests")

    # 12. Store the new token, and give it to the gateway.
    # `mcp.set_secret` replaces the secret with `sbx secret set`; the block of step 5 still
    # removes it. A gateway fills the header when it connects to the server, then keeps that
    # connection, and the header it sent: unloading the server and loading it again makes it
    # connect anew, with the new secret.
    await mcp.set_secret(server, PLACEHOLDER, rotated)
    try:
        answer = await echo(mcp_client, url)
        print(f"new secret stored, echo answers: {answer}")
    except Exception as error:
        print(f"new secret stored, echo still fails: {error}")
        await sandbox.unload_mcp_server(server)
        await sandbox.load_mcp_server(server)
        print(f"server reloaded, echo answers: {await echo(mcp_client, url)}")
    await ensure_absent(sandbox, rotated)
    await sandbox.unload_mcp_server(server)


async def echo(client: mcp.SandboxClient, url: str) -> str:
    """Calls `echo` through the gateway at `url`, from inside the sandbox.

    It raises the error of `mcp.SandboxClient` when the client fails or the tool reports an
    error.
    """
    return await client.call(url, "echo", {"text": "hello from the sandbox"})


async def ensure_absent(sandbox: Sandbox, token: str) -> None:
    """Checks that `token` appears nowhere in the environment of `sandbox`, or ends the run."""
    env = await sandbox.exec(["env"], check=True)
    if token in env.stdout:
        raise SystemExit("error: the token is visible inside the sandbox")
    print("the token is nowhere in the environment of the sandbox")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above delete the sandbox, remove the registration and the secret, and
    # stop the server on the way out.
    fastsandbox.run(main())
