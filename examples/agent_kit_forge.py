"""The `claude` kit forged without the CLI: its arguments, and MCP servers given by a mixin.

The same sandbox as `agent-kit-args`, from a package forged through the
socket alone, into a directory. The forge rebuilds the kit from its published
image: the daemon pulls and exports it, and the descriptor of the kit is read
from the image. The values of `Kit(args=…)` are checked as the CLI checks
them, against the values or the pattern the kit declares: a value the kit
refuses, or an argument it does not declare, is an `InvalidKitError` before
anything is created. They are then substituted in the commands of the kit and
set in its variables: the sandbox gets `CLAUDE_MODEL` and
`CLAUDE_REASONING_EFFORT`, and the install command of the kit writes them
into `~/.claude/settings.json`.

The MCP server of the examples is served by this script on a loopback port
of the host. `Mixin.mcp` registers it in Claude Code at install time
(`claude mcp add`, inside the sandbox): no file is written on the host and
nothing is registered with the daemon. Its bearer token, random and different
at every run, is given at creation in the variable the server names
(`McpServer.env`). The example reads what Claude Code registered, in
`~/.claude.json`, and runs the MCP client of the examples
(`common/programs/mcp_client.py`) inside the sandbox, at that URL and with
those headers: it opens a session as Claude Code would, lists the tools of
the server and calls `sum`, and the server checks the token of every request.
The mixin also registers a remote server, whose bearer is read from a
variable of the sandbox, and a stdio server, a Python program Claude Code
would start in the sandbox: the example only reads the registration of the
first, and never calls it; it starts the second as Claude Code would. The
servers are plain data: the example prints them in the JSON form a program
in another language declares them in.

The kit is resolved as the CLI resolves it, the order of its effective
capabilities included: the daemon authorizes the credential it declares,
`anthropic`, as for a sandbox the CLI creates, and the proxy would write the
credential stored for it into the requests of the agent. The example checks
that the creation withholds nothing (`Created.withheld`); it never starts
Claude Code, so that no credential is sent.

It needs no `sbx` CLI. The sandbox is removed when the example ends; the
package stays under `examples/target/forged/agent-kit-forge`.

Run it with:

    just example agent-kit-forge
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import fastsandbox
from common import mcp
from fastsandbox import Agent, Kit, KitForge, McpServer, Mixin

if TYPE_CHECKING:
    from fastsandbox import Sandbox

OUTPUT = Path(__file__).parent / "target" / "forged" / "agent-kit-forge"
"""Where the package is written."""

MODEL = "claude-haiku-5-5"
"""The model chosen for the sandbox."""

EFFORT = "low"
"""The effort chosen for the sandbox."""

SERVER = "example-tools"
"""The name Claude Code knows the MCP server of the examples under."""

REMOTE = "https://mcp.example.com/mcp"
"""The remote MCP server registered beside it, in a reserved domain: never called."""

REMOTE_TOKEN = "EXAMPLE_DOCS_TOKEN"
"""The variable of the sandbox holding the bearer of the remote server."""

STDIO = "example-files"
"""The name Claude Code knows the stdio server of the example under."""

STDIO_SERVER = """
import json, sys
for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    if message.get("method") == "initialize":
        answer = {"result": {"protocolVersion": "2025-03-26", "capabilities": {},
                             "serverInfo": {"name": "example-files", "version": "0.0.0"}}}
    else:
        answer = {"error": {"code": -32601, "message": "method not found"}}
    print(json.dumps({"jsonrpc": "2.0", "id": message["id"], **answer}), flush=True)
"""
"""A stdio MCP server, run by `python3 -c`: it answers `initialize`, and `-32601` to the rest."""

SETTINGS = "/home/agent/.claude/settings.json"
"""The settings of Claude Code in the sandbox, written by the install command of the kit."""

CLAUDE_CONFIG = "/home/agent/.claude.json"
"""The configuration of Claude Code in the sandbox, where `claude mcp add` registers servers."""


async def main() -> None:
    """Forges the `claude` kit with its arguments and an MCP mixin, then checks the sandbox."""
    # 1. Connect to the daemon of the current user.
    # `connect` finds the socket of `sandboxd`, checks the health of the daemon and refuses an
    # API version the library was not audited on, before anything is created.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)
    # `Agent` lists the agents `sbx` knows, each the published kit of its name.
    print(f"the agents fastsandbox knows: {', '.join(Agent)}")

    # 2. Serve the MCP tools of the examples on the host.
    # `HttpServer` serves them over streamable HTTP on a loopback port of the host, and answers
    # only the requests that carry its bearer token, random and new at every run: the token, not
    # the origin of a request, tells the sandbox apart from the other processes of the host. The
    # port is part of the mixin that registers the server in the agent, and so of the kit images
    # the daemon assembles for it: the server listens on `mcp.PORT`, the same at every run, so
    # that the next run reuses them; a free port at every run would make a new mixin each time.
    # The server stops when the block ends.
    token = mcp.dummy_token()
    async with mcp.HttpServer(token, port=mcp.PORT) as http:
        # 3. Declare the MCP servers of the agent.
        # `McpServer.host` is a server of the host: the sandbox reaches it at
        # `http://host.docker.internal:<port>/mcp`, and its proxy forwards the requests to the
        # loopback of the host as `localhost:<port>`. Its bearer token is read from a variable
        # of the sandbox the server names (`token_env`), given at creation (step 6).
        tools = McpServer.host(SERVER, http.port)
        print(f"MCP server listening on {http.url}, given to Claude Code at {tools.url}")
        # `McpServer.remote` is a server the agent calls over the network itself, sent the
        # content of a variable of the sandbox as its bearer (`with_bearer_env`). A dummy
        # bearer here; for a real key, a `ProxiedKey` for its host in that variable, so that
        # the sandbox holds a placeholder and never the key.
        docs = McpServer.remote("example-docs", REMOTE).with_bearer_env(REMOTE_TOKEN)
        # `McpServer.stdio` is a program the agent starts inside the sandbox and speaks to
        # over its standard input and output: here a program given to `python3 -c`.
        files = McpServer.stdio(STDIO, "python3").with_args("-c", STDIO_SERVER)
        # A server is plain data: its JSON form is how a sandbox spec holds it, and how a
        # program in another language declares it.
        for server in (tools, docs):
            print(f"declared as JSON: {json.dumps(server.to_json())}")

        # 4. Compose the kit: the agent, the mixin of its servers, and its arguments.
        # `Mixin.mcp` builds the mixin that registers the servers in the configuration of the
        # agent, inside the sandbox, at install time (`claude mcp add` for Claude Code): no
        # file is written on the host, nothing is registered with the daemon, and the hosts of
        # the servers reached at a URL are allowed. The tokens are not part of it: one package
        # serves sandboxes with tokens of their own. `Kit.args` are the kit arguments, as
        # `sbx create --kit-arg` takes them.
        kit = Kit(
            base=Agent.CLAUDE.value,
            mixins=(Mixin.mcp(Agent.CLAUDE, tools, docs, files),),
            args={"model": MODEL, "reasoningEffort": EFFORT},
        )

        # 5. Forge the package into a directory.
        # `KitForge` forges through the socket alone, without the `sbx` CLI: the daemon pulls
        # the published image of the kit, once, and exports it, and the forge reads the
        # descriptor of the kit from it. It checks each argument against the values or the
        # pattern the kit declares, as the CLI does (an `InvalidKitError` otherwise, before
        # anything is created), substitutes the values in the commands of the kit and sets them
        # in its variables. Given `output`, it writes the package into that directory, which
        # `KitPackage.open` reads back in a later run.
        print(
            f"forging the {kit.label} kit: rebuilt from its image, "
            f"with model={MODEL} and reasoningEffort={EFFORT}",
        )
        package = await KitForge(client).forge(kit, output=OUTPUT)
        artifact = package.kit_artifacts[0]
        print(
            f"the kit declares the arguments {', '.join(artifact['args'])}; "
            f"their values: {json.dumps(artifact['v3ArgValues'])}"
        )

        # 6. Create the sandbox, with the tokens of the servers.
        # `McpServer.env(token)` is the variable that gives the server of the host its token,
        # `DOCKER_SANDBOX_MCP_EXAMPLE_TOOLS_TOKEN`; the remote server gets a dummy bearer in
        # its own. Claude Code reads them when it connects. The creation answers with the
        # credentials of the kit the daemon does not authorize (`Created.withheld`): the kit is
        # resolved as the CLI resolves it, so the daemon authorizes the `anthropic` one, and
        # none is withheld. `async with` deletes the sandbox when the block ends, and
        # `sandbox.running()` holds the session that keeps it running.
        env = {**tools.env(token), REMOTE_TOKEN: mcp.dummy_token()}
        name = fastsandbox.unique_name("example-kit-forge")
        creation = client.create(name, kit=package, env=env)
        async with creation as sandbox, sandbox.running():
            withheld = creation.created.withheld if creation.created is not None else []
            if withheld:
                raise SystemExit(f"error: the daemon withholds {', '.join(withheld)}")
            print("the daemon withholds no credential: the anthropic one of the kit is authorized")

            # 7. Check the arguments, in the variables and the settings of the sandbox.
            await check_arguments(sandbox)

            # 8. Read what Claude Code registered, and use each server as it would.
            # Claude Code itself is never started, so that no credential is sent: the checks
            # run from inside the sandbox, with what the install commands of the mixin wrote.
            registered = await registrations(sandbox)
            await check_server(sandbox, http, registered)
            check_remote(registered, docs.name)
            await check_stdio(sandbox, registered)


async def check_arguments(sandbox: Sandbox) -> None:
    """Checks that the sandbox got the arguments of the kit, in its variables and its settings."""
    # The kit sets each argument in a variable of the sandbox. `check=True` turns a failed
    # command into a `CommandFailedError`: `printenv` fails when a variable is not set.
    output = await sandbox.exec(["printenv", "CLAUDE_MODEL", "CLAUDE_REASONING_EFFORT"], check=True)
    env = output.stdout.splitlines()
    if env != [MODEL, EFFORT]:
        raise SystemExit(f"error: unexpected environment: {env}")
    print(f"environment of the sandbox: CLAUDE_MODEL={MODEL}, CLAUDE_REASONING_EFFORT={EFFORT}")
    # The install command of the kit writes them into the settings Claude Code reads when it
    # starts. Only the two fields written from the arguments are read.
    settings = json.loads(await sandbox.read_file(SETTINGS))
    if settings.get("model") != MODEL or settings.get("effortLevel") != EFFORT:
        raise SystemExit(
            f"error: unexpected settings: model {settings.get('model')!r}, "
            f"effortLevel {settings.get('effortLevel')!r}"
        )
    print(f"~/.claude/settings.json: model {MODEL}, effortLevel {EFFORT}")


async def registrations(sandbox: Sandbox) -> dict[str, Any]:
    """The MCP servers Claude Code registered in the sandbox, by name, read from its configuration.

    `claude mcp add`, run by the install commands of the mixin, writes them under `mcpServers`
    in `~/.claude.json`; `read_file` gives the file as bytes.
    """
    servers = json.loads(await sandbox.read_file(CLAUDE_CONFIG)).get("mcpServers")
    if not isinstance(servers, dict) or not servers:
        raise SystemExit(f"error: {CLAUDE_CONFIG} registers no MCP server")
    return servers


async def check_server(sandbox: Sandbox, http: mcp.HttpServer, registered: dict[str, Any]) -> None:
    """Uses the MCP server of the host from inside the sandbox, as Claude Code would.

    The MCP client of the examples opens a session at the URL and with the headers Claude Code
    registered, lists the tools and calls `sum`; the server is to receive the token given at
    creation in every request.
    """
    server = registered.get(SERVER)
    if not isinstance(server, dict) or not isinstance(server.get("url"), str):
        raise SystemExit(f"error: {CLAUDE_CONFIG} registers no URL for {SERVER}")
    url: str = server["url"]
    # Claude Code registers a reference to the variable of the token, which it expands at
    # each request; the client of the examples expands it from the environment of the sandbox
    # as well. Its requests go through the proxy of the sandbox, as those of the agent do.
    headers = {str(key): str(value) for key, value in (server.get("headers") or {}).items()}
    print(f"~/.claude.json registers {SERVER}: {server.get('type')} {url}")
    client = await mcp.SandboxClient.install(sandbox)
    session = await client.session(url, [("sum", {"a": 2, "b": 3})], headers=headers)
    if "sum" not in session.tools:
        raise SystemExit(f"error: the server lists {session.tools}, no sum")
    answer = session.calls[0].text_or_raise() if session.calls else None
    if answer != "5":
        raise SystemExit(f"error: the server answered sum(2, 3) = {answer}")
    print(
        f"from inside the sandbox, the server lists {', '.join(session.tools)} "
        "and answers sum(2, 3) = 5"
    )
    # The server counts the requests that carried its token, and those it refused.
    if http.authorized == 0 or http.refused:
        raise SystemExit(
            f"error: the server received {http.authorized} requests with its token, "
            f"{http.refused} without"
        )
    print(f"the server received the token given at creation ({http.authorized} requests)")


def check_remote(registered: dict[str, Any], name: str) -> None:
    """Checks the registration of the remote server `name`: its URL, and its bearer variable.

    Claude Code registers the variable, `${EXAMPLE_DOCS_TOKEN}`, which it expands at each
    request: the token itself is not in its configuration. The example never calls the server.
    """
    server = registered.get(name)
    if not isinstance(server, dict):
        raise SystemExit(f"error: {CLAUDE_CONFIG} registers no {name}")
    bearer = (server.get("headers") or {}).get("Authorization") == f"Bearer ${{{REMOTE_TOKEN}}}"
    if server.get("type") != "http" or server.get("url") != REMOTE or not bearer:
        raise SystemExit(
            f"error: unexpected registration of {name}: {server.get('type')} "
            f"{server.get('url')}, bearer {'given' if bearer else 'not the one given'}"
        )
    print(f"~/.claude.json registers {name} at {REMOTE}, bearer from {REMOTE_TOKEN}")


async def check_stdio(sandbox: Sandbox, registered: dict[str, Any]) -> None:
    """Starts the stdio server with the command Claude Code registered, as it would, and greets it.

    Claude Code speaks MCP to such a server over its standard input and output, one JSON message
    per line; the example sends the `initialize` request Claude Code sends first, and reads the
    name the server answers with.
    """
    server = registered.get(STDIO)
    if not isinstance(server, dict) or not isinstance(server.get("command"), str):
        raise SystemExit(f"error: {CLAUDE_CONFIG} registers no command for {STDIO}")
    command = [server["command"], *(str(arg) for arg in server.get("args") or [])]
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "agent-kit-forge", "version": "0.0.0"},
        },
    }
    # `attach` starts the command with its standard input open, where `exec` gives it none.
    # `collect` writes the request, closes the input, which ends the server, and reads all
    # it wrote until it exits.
    session = await sandbox.attach(command)
    output = await session.collect(json.dumps(request) + "\n")
    try:
        answered = json.loads(output.stdout)["result"]["serverInfo"]["name"]
    except (ValueError, KeyError, TypeError):
        stderr = output.stderr.decode(errors="replace").strip()
        raise SystemExit(f"error: {STDIO} did not answer initialize: {stderr}") from None
    if server.get("type") != "stdio" or answered != STDIO:
        raise SystemExit(
            f"error: unexpected stdio server: {server.get('type')}, answering as {answered}"
        )
    print(f"~/.claude.json registers {STDIO}, started as Claude Code would: it answers")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above stop the server and remove the sandbox on the way out.
    fastsandbox.run(main())
