"""Kiro in a throw-away sandbox, with the MCP server of the examples.

The example registers itself as a local MCP server (`sbx mcp add`), checks it
against the MCP policy of the daemon, loads it into the gateway of the sandbox,
calls its `sum` tool from inside the sandbox, then starts the agent session:
ask the agent to call the `sum`, `echo` or `host_time` tool. The sandbox and
the registration are removed when the session ends. When `sbx` starts this
script as the MCP server, it serves MCP on its standard input and output
instead of running the example.

It takes the arguments of `agent-kiro`: the directory the agent works on,
mounted read-write at the same path, and arguments for the agent after `--`.

Credentials: none that `sbx` can inject for Kiro, which it knows no service
secret for. Sign in with the device flow the agent offers on first run, or set
`KIRO_API_KEY`, given to the agent process as is: its value is visible inside
the sandbox.

Run it with:

    just example agent-kiro-mcp
    just example agent-kiro-mcp ~/my-project
    just example agent-kiro-mcp ~/my-project -- "explain this project"
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import fastsandbox
from common import host, mcp, terminal
from fastsandbox import Agent, ProxiedKey
from fastsandbox.exceptions import InvalidRequestError

AGENT = Agent.KIRO
"""The agent of the example: Kiro, run by the published kit `kiro`."""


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
    # The kit cache of the client forges its package without the `sbx` CLI on first use: the
    # daemon pulls the image of the kit once, then forging takes a few seconds. The package
    # holds the kit as the CLI resolves it, so the daemon treats the credential the kit
    # declares as it does for a sandbox `sbx create kiro` makes.
    print(f"forging the {AGENT.value} kit without the sbx CLI", file=sys.stderr)
    package = await client.package(AGENT.value)

    # 4. Read the keys of the agent from the environment, as proxied keys.
    # `Agent.KIRO.keys` is the profile of the agent, as `docker-sandbox-kit` writes it: the services
    # whose key it takes, and the variables it reads each one from, the first one preferred. For
    # Kiro it is empty: `sbx` knows no service for its key, so no kit declares hosts a proxy could
    # write it for, and this loop gives the proxy nothing; the key of Kiro goes to the agent as it
    # is instead (step 6). The loop stays so that the example follows the profile of the agent, as
    # every agent example does: `ProxiedKey.for_service` would make each key one for the hosts the
    # kits of the package inject its service into, and raise `InvalidRequestError` for a service no
    # kit declares, a key then left out.
    keys: list[ProxiedKey] = []
    for agent_key in AGENT.keys:
        env = next((env for env in agent_key.env if os.environ.get(env)), None)
        if env is None:
            continue
        try:
            keys.append(ProxiedKey.for_service(package, agent_key.service, env, os.environ[env]))
        except InvalidRequestError as error:
            print(f"{env} is left out: {error}", file=sys.stderr)

    # 5. Write the creation request of the sandbox.
    # The package gives the request of its kit. Each key sets its placeholder, `sbx-cs-…`, in
    # the variable the agent reads (`with_proxied_key`): the sandbox never holds the key. As
    # `sbx run` does, the SSH agent of the host is forwarded to the sandbox, unless the
    # `ssh.agentForwardingEnabled` setting of the daemon turns it off: `host.ssh_agent_socket`
    # reads the settings as the CLI does. The workspace is mounted read-write at its own path:
    # the agent changes the files of the host.
    name = fastsandbox.unique_name(f"example-{AGENT.value}")
    request = package.request(name).model_copy(
        update={"ssh_agent_socket_path": await host.ssh_agent_socket(client)}
    )
    for key in keys:
        request = request.with_proxied_key(key)
    if workspace is not None:
        request = request.with_workspace(workspace)
        print(
            f"workspace {workspace}: mounted read-write, the agent changes its files",
            file=sys.stderr,
        )

    # 6. Describe the agent session, as `sbx run` opens it.
    # `sandboxd` starts the agent with the environment of the session request only, and the
    # CLI fills it from the host. `host.agent_session` adds what `sbx run` passes: the terminal
    # type (`TERM`, `COLORTERM`), so that the agent draws its interface with the right
    # capabilities and colors; the time zone (`TZ`), UTC otherwise; the desktop session of the
    # host as `SBX_HOST_*` variables, through which the agent opens a URL in the browser of the
    # host; and the SSH agent socket. The session gets a terminal of the size of the local
    # window, and the arguments read after `--`.
    session = await host.agent_session(client, terminal.size(), agent_args)
    # Kiro reads its key from `KIRO_API_KEY`, which `sbx` knows no service for: no proxy can write
    # it in place of a placeholder. `Agent.KIRO.forwarded_env` names such variables; those the
    # environment holds go to the agent process as they are, and their values are visible inside the
    # sandbox.
    forwarded = {env: value for env in AGENT.forwarded_env if (value := os.environ.get(env))}
    if forwarded:
        session = session.model_copy(update={"env": {**session.env, **forwarded}})
        print(
            f"{', '.join(forwarded)} given to the agent as is: its value is visible inside the "
            "sandbox",
            file=sys.stderr,
        )

    # 7. Register the MCP server, then create the sandbox and keep it running.
    # MCP servers are registered on the host, with `sbx mcp add`; the daemon then loads them
    # into the gateway of a sandbox. `mcp.registered` registers this very script as a local
    # server, started as `<python> <this script> mcp-serve`, once the MCP policy of the daemon
    # allows it (`client.mcp.check_registration`). A registration is global state of `sbx`:
    # the block removes it on the way out (`sbx mcp rm`), after the sandbox, whatever happens,
    # Ctrl-C included. Used as `async with`, the creation deletes the sandbox the same way; and
    # a sandbox only stays running while a session holds it, which `running()` does.
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(kit=package, request=request)
    async with (
        mcp.registered(client, f"{name}-tools") as registration,
        creation as sandbox,
        sandbox.running(),
    ):
        # 8. Say which credentials the daemon withholds from the sandbox.
        # The kits declare the credentials of their agent by service, and the daemon gives the
        # sandbox the value it holds for each only when it authorizes it. `created.withheld` names
        # those it does not authorize: the proxy injects nothing for them. A proxied key does not
        # depend on that authorization. `sbx` knows no service for Kiro: its own key is never among
        # them.
        if creation.created and creation.created.withheld:
            print(
                "the daemon withholds the credentials the kits declare: "
                f"{', '.join(creation.created.withheld)}",
                file=sys.stderr,
            )

        # 9. Give the keys to the proxy of the sandbox.
        # One call carries every key, since they replace the custom secrets of the sandbox. From now
        # on, the proxy writes each key in place of its placeholder in the requests to its hosts,
        # and nowhere else; nothing is stored, and the keys go with the sandbox. For Kiro, `keys` is
        # always empty (step 4): the agent uses `KIRO_API_KEY` when step 6 gave it, or signs in with
        # the device flow it offers on first run.
        if keys:
            await sandbox.push_proxied_keys(*keys)
            given = "; ".join(f"{key.env} for {', '.join(key.hosts)}" for key in keys)
            print(
                f"keys given to the proxy of the sandbox, which holds their placeholders: {given}",
                file=sys.stderr,
            )
        else:
            print(
                "no key in the environment: the agent uses the credential the daemon holds for "
                "its kit, or offers its own login",
                file=sys.stderr,
            )

        # 10. Load the MCP server into the gateway of the sandbox, and check it from inside.
        # The daemon starts the server for this sandbox, and the agent reaches its tools
        # through the gateway. The gateway answers inside the sandbox only, through its proxy:
        # `mcp.check_gateway` copies an MCP client into the sandbox, lists the tools of the
        # gateway and calls `sum(2, 3)` as the agent will, and fails the run unless it answers 5.
        await sandbox.load_mcp_server(registration.name)
        await mcp.check_gateway(sandbox)
        print(
            f"MCP server {registration.name} loaded: ask the agent to call its `sum` tool",
            file=sys.stderr,
        )

        # 11. Start the agent, and relay the local terminal to it until it exits.
        # `terminal.relay` switches the terminal to raw mode, so that every key, Ctrl-C
        # included, reaches the agent, and follows the size of the window; it returns the exit
        # code of the agent once its output ends.
        code = await terminal.relay(await sandbox.agent_session(session))
        print(f"agent exited with code {code}", file=sys.stderr)
    print(f"sandbox {name} deleted", file=sys.stderr)


if __name__ == "__main__":
    # `sbx` starts this script as the MCP server of the examples, with `mcp-serve`: it then
    # serves the `sum`, `echo` and `host_time` tools on its standard input and output, which
    # carry the MCP session, and does nothing else. The server runs an event loop of its own,
    # so this comes before `fastsandbox.run`, and nothing else may write to standard output.
    if not mcp.serve_if_requested():
        # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
        # `async with` block above deletes the sandbox and removes the registration on the way
        # out.
        fastsandbox.run(main())
