"""Kiro in a throw-away sandbox, with the MCP server of the examples.

The example asks the MCP policy of the daemon whether it may register itself as
a local MCP server, registers itself (`sbx mcp add`), loads the server into the
gateway of the sandbox, and checks from inside the sandbox that the gateway
serves its tools: it calls the `sum` tool through the gateway. It then starts
the agent session: ask the agent to call the `sum`, `echo` or `host_time` tool.
The sandbox, then the registration, are removed when the session ends. When
`sbx` starts this script as the MCP server, it serves MCP on its standard input
and output instead of running the example.

It takes the arguments of `agent-kiro`: the directory the agent works on,
mounted read-write at the same path, and arguments for the agent after `--`.

Credentials: none that `sbx` can inject for Kiro, which it knows no service
secret for. Sign in with the device flow the agent offers on first run, or set
`KIRO_API_KEY`, given to the session of the agent as it is: unlike a key the
proxy holds, its value is then visible inside the sandbox.

The last command runs the prompt without a terminal, as the last one of
`agent-kiro` does.

Run it with:

    just example agent-kiro-mcp
    just example agent-kiro-mcp ~/my-project
    just example agent-kiro-mcp ~/my-project -- "explain this project"
    just example agent-kiro-mcp ~/my-project -- --no-interactive "explain this project"
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from common import host, mcp, terminal
from fastsandbox import Agent
from fastsandbox.models import McpServerCheck

if TYPE_CHECKING:
    from fastsandbox import Client, KitPackage

AGENT = Agent.KIRO
"""The agent of the example: Kiro, run by the published kit `kiro`."""

SERVER_COMMAND = [sys.executable, str(Path(__file__).resolve()), mcp.SERVE_ARG]
"""The command `sbx` starts the MCP server of the example with: this very script, run by the
Python that runs the example, with `mcp-serve`, the argument on which it serves the tools of the
examples instead of running the example (`mcp.serve_if_requested`)."""


def parse_arguments() -> tuple[str | None, list[str]]:
    """Reads `[PATH] [-- AGENT_ARGS...]` from the command line, as `sbx run kiro` reads it.

    `--help` prints the docstring of this script. Exits with an error message when the
    workspace is not a directory, or when more than one path comes before `--`.

    Returns:
        The workspace, the real path of the host directory the agent works on, or `None` when
        none is given; and the arguments of the agent, read after `--`.
    """
    words = sys.argv[1:]
    # Everything after the first `--` belongs to the agent, its options included, so it never
    # reaches the parser.
    if "--" in words:
        split = words.index("--")
        words, agent_args = words[:split], words[split + 1 :]
    else:
        agent_args = []
    parser = argparse.ArgumentParser(
        prog="just example agent-kiro-mcp",
        usage="%(prog)s [-h] [PATH] [-- AGENT_ARGS...]",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "path",
        nargs="?",
        metavar="PATH",
        help="the directory the agent works on, mounted read-write at the same path",
    )
    path: str | None = parser.parse_args(words).path
    if path is None:
        return None, agent_args
    # The daemon mounts the directory at its own path inside the sandbox: give it the real
    # path, `~` expanded and symbolic links resolved, as `sbx run` does.
    workspace = Path(path).expanduser().resolve()
    if not workspace.is_dir():
        parser.error(f"workspace {path}: no such directory")
    return str(workspace), agent_args


async def main() -> None:
    """Runs Kiro with the MCP server of the examples until its session ends."""
    # 1. Read the command line, as `sbx run kiro [PATH] [-- AGENT_ARGS...]` reads it.
    # Without a workspace, nothing of the host is mounted: the agent works in the filesystem
    # of the sandbox, which goes away with it.
    workspace, agent_args = parse_arguments()

    # 2. Connect to the daemon of the current user.
    # `connect` finds the socket of `sandboxd` and checks the API version it speaks: a daemon
    # the library was not audited on is refused here, before anything is created. The example
    # prints on standard error: standard output belongs to the agent once its session starts.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 3. Get the kit of the agent, `kiro`, published as `docker.io/sbx/kiro:latest`.
    # The kit cache of the client forges its package without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then forging takes a few seconds. The package holds the kit
    # as the CLI resolves it, so the daemon treats the sandbox as one `sbx create kiro` makes.
    # `package.kit_refs` names the kits of the package, base kit first: the published one, by its
    # reference.
    package = await client.package(AGENT.value)
    print(f"the {AGENT.value} kit of {package.kit_refs[0]} is ready", file=sys.stderr)

    # 4. Ask the MCP policy of the daemon whether the MCP server of the example may be registered.
    # The server is this very script: `sbx` will start it on the host with `SERVER_COMMAND`, for
    # each sandbox that loads it. Its name is unique to the run, as the name of the sandbox is.
    # The daemon answers whether its MCP policy allows that server, as `sbx mcp add` asks before
    # it registers one: a refused server ends the run here, before anything is registered or
    # created.
    name = fastsandbox.unique_name(f"example-{AGENT.value}")
    server = f"{name}-tools"
    check = await client.mcp.check_registration(McpServerCheck.local(server, SERVER_COMMAND))
    if not check.allowed:
        raise SystemExit(f"error: the MCP policy of the daemon refuses the server {server}")
    print(f"the MCP policy of the daemon allows the server {server}", file=sys.stderr)

    # 5. Register the server on the host, then run the sandbox of the agent with it.
    # The registry of MCP servers is a file of the `sbx` CLI, not of the daemon: `mcp.registered`
    # registers `SERVER_COMMAND` with `sbx mcp add`, and removes it with `sbx mcp rm` when the
    # block ends, after the sandbox is deleted, whatever happens, Ctrl-C included; it would stay
    # in the registry otherwise. Should the removal fail after a failed run, Python reports both
    # errors, the one of the run first.
    async with mcp.registered(server, SERVER_COMMAND):
        await run_sandbox(client, package, name, server, workspace, agent_args)


async def run_sandbox(
    client: Client,
    package: KitPackage,
    name: str,
    server: str,
    workspace: str | None,
    agent_args: list[str],
) -> None:
    """Runs the sandbox of the agent, with the MCP server `server` in its gateway, then deletes it.

    Steps 6 to 13 of the example: the key of the agent, the sandbox, the gateway checked from
    inside, and the session of the agent in the local terminal, until the agent exits.

    Args:
        client: The client of the daemon.
        package: The package of the kit of the agent.
        name: The name of the sandbox.
        server: The name of the MCP server registered at step 5.
        workspace: The real path of the host directory the agent works on, or `None`.
        agent_args: The arguments of the agent, read after `--`.
    """
    # 6. Read the key of the agent from the environment, as variables of its session.
    # The keys of the profile of the agent that go to the proxy, `Agent.KIRO.keys`, are none:
    # `sbx` knows no service for the key of Kiro, so no kit declares the hosts a `ProxiedKey`
    # would be written for, and no proxy can write it in place of a placeholder. The profile
    # names instead the variables that go into the sandbox as they are, `Agent.KIRO.forwarded_env`:
    # `KIRO_API_KEY`. Those the environment holds go into the session of the agent (step 8).
    forwarded = {env: value for env in AGENT.forwarded_env if (value := os.environ.get(env))}

    # 7. Write the creation request of the sandbox.
    # The package gives the request of its kit. The key is no part of it: it goes into the
    # session of the agent, at step 8. As `sbx run` does, the SSH agent of the host is forwarded
    # to the sandbox, unless the `ssh.agentForwardingEnabled` setting of the daemon turns it off:
    # `host.ssh_agent_socket` reads the settings as the CLI does. The workspace is mounted
    # read-write at its own path: the agent changes the files of the host, and nothing has to be
    # copied back.
    request = package.request(name).model_copy(
        update={"ssh_agent_socket_path": await host.ssh_agent_socket(client)}
    )
    if workspace is not None:
        request = request.with_workspace(workspace)
        print(
            f"workspace {workspace}: mounted read-write, the agent changes its files",
            file=sys.stderr,
        )

    # 8. Describe the agent session, as `sbx run` opens it, with the key of the agent.
    # `sandboxd` starts the agent with the environment of the session request only, and the
    # CLI fills it from the host. `host.agent_session` adds what `sbx run` passes: the terminal
    # type (`TERM`, `COLORTERM`), so that the agent draws its interface with the right
    # capabilities and colors; the time zone (`TZ`), UTC otherwise; the desktop session of the
    # host as `SBX_HOST_*` variables, through which the agent opens a URL in the browser of the
    # host; and the SSH agent socket. The session gets a terminal of the size of the local
    # window, and the arguments read after `--`. The key comes in clear, as a variable of the
    # session: unlike a key the proxy holds, the agent and every command it runs can read its
    # value inside the sandbox.
    session = await host.agent_session(client, terminal.size(), agent_args)
    if forwarded:
        session = session.model_copy(update={"env": {**session.env, **forwarded}})

    # 9. Create the sandbox, and keep it running.
    # Used as `async with`, the creation deletes the sandbox when the block ends, whatever
    # happens, Ctrl-C included: the session, the key it was given and the gateway of the sandbox
    # go with it, before step 5 removes the registration. A sandbox only stays running while a
    # session holds it: the daemon stops it about 30 seconds after the last one closes, and
    # `running()` holds one for as long as the agent runs.
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(kit=package, request=request)
    async with creation as sandbox, sandbox.running():
        # 10. Say which credentials the daemon withholds, and how the agent signs in.
        # A kit declares the credentials of its agent by service, and the daemon gives the sandbox
        # the value it holds for each only when it authorizes it. `created.withheld` names those
        # it does not authorize: the proxy injects nothing for them, and the agent asks for a
        # login. `sbx` knows no service for Kiro: its own key is never among them. The agent uses
        # `KIRO_API_KEY` when step 8 gave it, or signs in with the device flow it offers on its
        # first run; the proxy of the sandbox holds no key for it.
        if creation.created and creation.created.withheld:
            print(
                "the daemon withholds the credentials the kit declares: "
                f"{', '.join(creation.created.withheld)}",
                file=sys.stderr,
            )
        if forwarded:
            print(
                f"{', '.join(forwarded)} given to the session of the agent as it is, visible "
                "inside the sandbox",
                file=sys.stderr,
            )
        else:
            print(
                f"no {', '.join(AGENT.forwarded_env)} in the environment: sign in with the device "
                "flow the agent offers",
                file=sys.stderr,
            )

        # 11. Load the MCP server into the gateway of the sandbox.
        # The gateway of the sandbox starts the registered server on the host, with
        # `SERVER_COMMAND`, and relays its tools inside the sandbox: until the server is loaded, the
        # gateway does not offer them.
        await sandbox.load_mcp_server(server)
        print(f"MCP server {server} loaded into the gateway of the sandbox", file=sys.stderr)

        # 12. Call the `sum` tool through the gateway from inside the sandbox, where the agent runs.
        # The gateway answers inside the sandbox only: its port on the host refuses the requests
        # that do not come through the proxy of the sandbox. `mcp.SandboxClient.install` copies the
        # MCP client of the examples, a script of the standard library, into the sandbox, whose
        # Python runs it: it talks to the gateway from there. The gateway names the tools of a
        # server after it: the listing gives the name of `sum` as the gateway offers it.
        gateway = await sandbox.mcp_gateway()
        if not gateway.url:
            raise SystemExit("error: the gateway of the sandbox has no URL")
        mcp_client = await mcp.SandboxClient.install(sandbox)
        listing = await mcp_client.list_tools(gateway.url)
        sum_tool = listing.tool("sum")
        if sum_tool is None:
            raise SystemExit("error: the gateway lists no sum tool")
        answer = await mcp_client.call(gateway.url, sum_tool, {"a": 2, "b": 3})
        if answer != "5":
            raise SystemExit(f"error: the gateway answered sum(2, 3) = {answer}")
        print(
            "checked from inside the sandbox: the gateway answers sum(2, 3) = 5, ask the agent to "
            "call its `sum` tool",
            file=sys.stderr,
        )

        # 13. Start the agent, and relay the local terminal to it until it exits.
        # `terminal.relay` switches the terminal to raw mode, so that every key, Ctrl-C
        # included, reaches the agent, and follows the size of the window; it returns the exit
        # code of the agent once its output ends.
        code = await terminal.relay(await sandbox.agent_session(session))
        print(f"the agent exited with code {code}", file=sys.stderr)
    print(f"sandbox {name} deleted", file=sys.stderr)


if __name__ == "__main__":
    # `sbx` starts this script as the MCP server of the examples, with `mcp-serve`: it then
    # serves the `sum`, `echo` and `host_time` tools on its standard input and output, which
    # carry the MCP session, and does nothing else. The server runs an event loop of its own,
    # so this comes before `fastsandbox.run`, and nothing else may write to standard output.
    if not mcp.serve_if_requested():
        # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
        # `async with` blocks above delete the sandbox, then remove the registration, on the way
        # out.
        fastsandbox.run(main())
