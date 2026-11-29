"""Kiro in a throw-away sandbox, through the socket alone.

The kit of the agent is forged without the `sbx` CLI, a sandbox is created
from it, and the terminal is plugged into the agent session, opened as `sbx run`
opens it, with the key of the agent when the environment holds one. The sandbox
is deleted when the session ends.

This is what `sbx run kiro` does, written with the library: a program that opens
agents for its users (an IDE, a web terminal, a tool of a team) does the same,
without the `sbx` CLI.

Like `sbx run kiro [PATH] [-- AGENT_ARGS...]`, the example takes the directory
the agent works on, mounted read-write at the same path, and arguments for the
agent after `--`: when the first is an option, they follow its default command;
otherwise, a prompt or a subcommand of the agent, they take its place, the
program of the kit kept. Without a directory, nothing of the host is mounted:
the agent works in the filesystem of the sandbox.

Credentials: none that `sbx` can inject for Kiro, which it knows no service
for: no proxy can hold its key. Sign in with the device flow the agent offers on
its first run, or set `KIRO_API_KEY`, given to the session of the agent as it
is: unlike a key the proxy holds, its value is then visible inside the sandbox.

The last command runs the prompt without a terminal: with `--no-interactive`,
Kiro prints its answer and exits, as the profile of the agent runs it
(`Agent.KIRO.headless`). An option, it follows the default command of the kit.

Run it with:

    just example agent-kiro
    just example agent-kiro ~/my-project
    just example agent-kiro ~/my-project -- "explain this project"
    just example agent-kiro ~/my-project -- --no-interactive "explain this project"
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import fastsandbox
from common import host, terminal
from fastsandbox import Agent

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
        prog="just example agent-kiro",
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
    """Runs Kiro in a throw-away sandbox until its session ends."""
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
    # holds the kit as the CLI resolves it, so the daemon treats the sandbox as one
    # `sbx create kiro` makes. `package.kit_refs` names the kits of the package, base kit
    # first: the published one, by its reference.
    package = await client.package(AGENT.value)
    print(f"the {AGENT.value} kit of {package.kit_refs[0]} is ready", file=sys.stderr)

    # 4. Read the key of the agent from the environment.
    # `Agent.KIRO.keys`, the services whose key the agent takes, is empty: `sbx` knows no
    # service for the key of Kiro, so no kit declares the hosts a `ProxiedKey` would be written
    # for, and no proxy can hold it. The profile names instead the variables that go into the
    # sandbox as they are, `Agent.KIRO.forwarded_env`: `KIRO_API_KEY`. Those the environment
    # holds are kept here for the session of the agent (step 6).
    forwarded = {env: value for env in AGENT.forwarded_env if (value := os.environ.get(env))}

    # 5. Write the creation request of the sandbox.
    # The package gives the request of its kit. The key is no part of it: it goes into the
    # session of the agent, at step 6. As `sbx run` does, the SSH agent of the host is forwarded
    # to the sandbox, unless the `ssh.agentForwardingEnabled` setting of the daemon turns it
    # off: `host.ssh_agent_socket` reads the settings as the CLI does. The workspace is mounted
    # read-write at its own path: the agent changes the files of the host, and nothing has to be
    # copied back.
    name = fastsandbox.unique_name(f"example-{AGENT.value}")
    request = package.request(name).model_copy(
        update={"ssh_agent_socket_path": await host.ssh_agent_socket(client)}
    )
    if workspace is not None:
        request = request.with_workspace(workspace)
        print(
            f"workspace {workspace}: mounted read-write, the agent changes its files",
            file=sys.stderr,
        )

    # 6. Describe the agent session, as `sbx run` opens it, with the key of the agent.
    # `sandboxd` starts the agent with the environment of the session request only, and the
    # CLI fills it from the host. `host.agent_session` adds what `sbx run` passes: the terminal
    # type (`TERM`, `COLORTERM`), so that the agent draws its interface with the right
    # capabilities and colors; the time zone (`TZ`), UTC otherwise; the desktop session of the
    # host as `SBX_HOST_*` variables, through which the agent opens a URL in the browser of the
    # host; and the SSH agent socket. The session gets a terminal of the size of the local
    # window, and the arguments read after `--`. The key read at step 4 joins its environment
    # in clear: unlike a key the proxy holds, the agent and every command it runs can read its
    # value inside the sandbox.
    session = await host.agent_session(client, terminal.size(), agent_args)
    session = session.model_copy(update={"env": {**session.env, **forwarded}})

    # 7. Create the sandbox, and keep it running while the session lasts.
    # Used as `async with`, the creation deletes the sandbox on the way out, whatever happens,
    # Ctrl-C included. The daemon stops a sandbox about 30 seconds after its last session
    # closes: `running()` holds one for the block, as long as the agent runs.
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(kit=package, request=request)
    async with creation as sandbox, sandbox.running():
        # 8. Say which credentials the daemon withholds from the sandbox.
        # A kit declares the credentials of its agent by service, and the daemon gives the sandbox
        # the value it holds for each only when it authorizes it. `created.withheld` names those
        # it does not authorize: the proxy injects nothing for them, and the agent asks for a
        # login. `sbx` knows no service for Kiro: its own key is never among them.
        if creation.created and creation.created.withheld:
            print(
                "the daemon withholds the credentials the kit declares: "
                f"{', '.join(creation.created.withheld)}",
                file=sys.stderr,
            )

        # 9. Say how the agent signs in.
        # With the key of step 4, Kiro uses it; without it, the agent offers its device flow
        # inside the session. There is no key to give to the proxy of the sandbox.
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

        # 10. Start the agent, and relay the local terminal to it until it exits.
        # `terminal.relay` switches the terminal to raw mode, so that every key, Ctrl-C
        # included, reaches the agent, and follows the size of the window; it returns the exit
        # code of the agent once its output ends.
        code = await terminal.relay(await sandbox.agent_session(session))
        print(f"the agent exited with code {code}", file=sys.stderr)
    print(f"sandbox {name} deleted", file=sys.stderr)


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` block above deletes the sandbox on the way out.
    fastsandbox.run(main())
