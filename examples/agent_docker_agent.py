"""Docker Agent in a throw-away sandbox, through the socket alone.

The kit of the agent is forged without the `sbx` CLI, a sandbox is created
from it, the credentials found in the environment are given to that sandbox
only, and the terminal is plugged into the agent session, opened as `sbx run`
opens it. The sandbox is deleted when the session ends.

This is what `sbx run docker-agent` does, written with the library: a program
that opens agents for its users (an IDE, a web terminal, a tool of a team) does
the same, without the `sbx` CLI.

Like `sbx run docker-agent [PATH] [-- AGENT_ARGS...]`, the example takes the
directory the agent works on, mounted read-write at the same path, and
arguments for the agent after `--`: when the first is an option, they follow
its default command; otherwise, a prompt or a subcommand of the agent, they
take its place, the program of the kit kept. Without a directory, nothing of
the host is mounted: the agent works in the filesystem of the sandbox.

Credentials: the key of any model provider: `ANTHROPIC_API_KEY`,
`OPENAI_API_KEY`, `GEMINI_API_KEY` (or `GOOGLE_API_KEY`), `OPENROUTER_API_KEY`,
`GROQ_API_KEY`, `MISTRAL_API_KEY`, `NEBIUS_API_KEY` or `XAI_API_KEY`: each
reaches the agent as a placeholder the proxy of the sandbox replaces in the
requests to the hosts of its provider, and the agent never sees it; a key whose
provider the kit declares no credential for is left out. A secret stored with
`sbx secret set` serves as well; without any, log in inside the session.

The last command runs the prompt without a terminal: with `--exec`, Docker
Agent prints its answer and exits, as the profile of the agent runs it
(`Agent.DOCKER_AGENT.headless`). An option, it follows the default command of
the kit.

Run it with:

    just example agent-docker-agent
    just example agent-docker-agent ~/my-project
    just example agent-docker-agent ~/my-project -- "explain this project"
    just example agent-docker-agent ~/my-project -- --exec "explain this project"
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import fastsandbox
from common import host, terminal
from fastsandbox import Agent, ProxiedKey
from fastsandbox.exceptions import InvalidRequestError

AGENT = Agent.DOCKER_AGENT
"""The agent of the example: Docker Agent, run by the published kit `docker-agent`."""


def parse_arguments() -> tuple[str | None, list[str]]:
    """Reads `[PATH] [-- AGENT_ARGS...]` from the command line, as `sbx run docker-agent` reads it.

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
        prog="just example agent-docker-agent",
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
    """Runs Docker Agent in a throw-away sandbox until its session ends."""
    # 1. Read the command line, as `sbx run docker-agent [PATH] [-- AGENT_ARGS...]` reads it.
    # Without a workspace, nothing of the host is mounted: the agent works in the filesystem
    # of the sandbox, which goes away with it.
    workspace, agent_args = parse_arguments()

    # 2. Connect to the daemon of the current user.
    # `connect` finds the socket of `sandboxd` and checks the API version it speaks: a daemon
    # the library was not audited on is refused here, before anything is created. The example
    # prints on standard error: standard output belongs to the agent once its session starts.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 3. Get the kit of the agent, `docker-agent`, published as `docker.io/sbx/docker-agent:latest`.
    # The kit cache of the client forges its package without the `sbx` CLI on first use: the
    # daemon pulls the image of the kit once, then forging takes a few seconds. The package
    # holds the kit as the CLI resolves it, so the daemon treats the credential the kit
    # declares as it does for a sandbox `sbx create docker-agent` makes.
    # `package.kit_refs` names the kits of the package, base kit first: the published one,
    # by its reference.
    package = await client.package(AGENT.value)
    print(f"the {AGENT.value} kit of {package.kit_refs[0]} is ready", file=sys.stderr)

    # 4. Read the keys of the agent from the environment, as proxied keys.
    # `Agent.DOCKER_AGENT.keys` is the profile of the agent, as `docker-sandbox-kit` writes it: the
    # services whose key it takes, and the variables it reads each one from, the first one
    # preferred. For Docker Agent, the keys of the model providers it can use: `anthropic` in
    # `ANTHROPIC_API_KEY`, `openai` in `OPENAI_API_KEY`, `google` in `GEMINI_API_KEY` or else
    # `GOOGLE_API_KEY`, and `openrouter`, `groq`, `mistral`, `nebius` and `xai`, each in its
    # `<PROVIDER>_API_KEY`. Every key the environment holds goes to the sandbox.
    # `ProxiedKey.for_service` makes each a key for the hosts the kits of the package inject its
    # service into, so that no provider receives the key of another; it raises
    # `InvalidRequestError` when no kit declares the service, a provider the kit of the agent
    # declares no credential for, and that key is then left out: it would have nowhere to go. The
    # values stay in the native extension, and only travel over the socket, to the daemon.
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
    # the agent changes the files of the host, and nothing has to be copied back.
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

    # 7. Create the sandbox, and keep it running while the session lasts.
    # Used as `async with`, the creation deletes the sandbox on the way out, whatever happens,
    # Ctrl-C included. The daemon stops a sandbox about 30 seconds after its last session
    # closes: `running()` holds one for the block, as long as the agent runs.
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(kit=package, request=request)
    async with creation as sandbox, sandbox.running():
        # 8. Say which credentials the daemon withholds from the sandbox.
        # The kit declares the credentials of the model providers its agent uses, and the daemon
        # gives the sandbox the value it holds for each (a secret stored with `sbx secret set`, for
        # instance) only when it authorizes it. `created.withheld` names those it does not
        # authorize: the proxy injects nothing for them. A proxied key does not depend on that
        # authorization.
        if creation.created and creation.created.withheld:
            print(
                "the daemon withholds the credentials the kit declares: "
                f"{', '.join(creation.created.withheld)}",
                file=sys.stderr,
            )

        # 9. Give the keys to the proxy of the sandbox.
        # The proxy takes the keys once the sandbox runs; the sandbox already holds their
        # placeholders, from its creation. One call carries every key, since they replace the custom
        # secrets of the sandbox. From now on, the proxy writes each key in place of its placeholder
        # in the requests to its hosts, and nowhere else; nothing is stored, and the keys go with
        # the sandbox. Without a key, Docker Agent uses the credentials the daemon holds for its
        # kit, unless the daemon withholds them; then log in inside the session.
        if keys:
            await sandbox.push_proxied_keys(*keys)
            given = "; ".join(f"{key.env} for {', '.join(key.hosts)}" for key in keys)
            print(f"keys given to the proxy of the sandbox: {given}", file=sys.stderr)
        else:
            print(
                "no key in the environment: the agent uses the credential the daemon holds for "
                "its kit, or offers its own login",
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
