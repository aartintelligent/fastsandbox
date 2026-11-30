"""Kiro triages an issue of a tracker on the host, through MCP, without a terminal.

An issue tracker runs on the host: the MCP server of the examples, this very
script started by `sbx`, serves it with the tools `list_issues`, `read_issue`
and `comment_issue`, over issues kept in a file. Issue #1 reports the bug of a
small project: the `sub` of a calculator in POSIX shell adds. The example
registers that server (`sbx mcp add`), copies the project into a throw-away
sandbox, loads the server into the gateway of the sandbox, and runs Kiro
on one prompt in its non-interactive mode, as `kiro chat --no-interactive` does: read issue #1,
find its cause in the code, and comment on the issue. No terminal opens. The
program then reads the tracker: the comment of the agent is there, written
through the tool. The sandbox, then the registration, are removed at the end.

This is the shape of an agent wired to the services of a team: a tracker, a
database, an internal API, served over MCP from the host, while the agent and
the code it reads stay in the sandbox. The agent reaches the service through
the tools it offers, and nothing else of the host. `agent-kiro` has the agent
review the same code into a file, and `agent-kiro-automation` fix it.

The command comes from the profile of the agent (`Agent.headless`), with the
program and the run options its kit declares:

    kiro chat --trust-all-tools --no-interactive <prompt>

Whether the kit of `kiro` points the agent at the gateway of its sandbox was
not measured, as it was for `claude`, `copilot` and `opencode`: without it, the
agent finds no tool of the tracker, and the example fails, saying so.

Credentials, required since nobody can log in: `KIRO_API_KEY` (paid plans),
given to the agent process as is: `sbx` knows no service secret for Kiro, so
the key is visible inside the sandbox.

It needs the `sbx` CLI on `PATH`, which keeps the registry of MCP servers. The
tracker of a run stays on the host, under `examples/target/tracker/`.

Run it with:

    just example agent-kiro-mcp
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from common import mcp, project
from common.summary import summarize
from fastsandbox import Agent, AgentRunner
from fastsandbox.models import McpServerCheck

if TYPE_CHECKING:
    from fastsandbox import AgentRun, Client, KitAgent, KitPackage

AGENT = Agent.KIRO
"""The agent of the example: Kiro, run by the published kit `kiro`."""

SCRIPT = Path(__file__).resolve()
"""This very script, which `sbx` starts as the MCP server of the example, with `mcp-serve`."""

TRACKERS = SCRIPT.parent / "target" / "tracker"
"""Where the tracker of each run is kept on the host, one file per run."""

WORKDIR = "/tmp/calc"
"""Where the project is copied in the sandbox, and where the agent works."""

PROMPT = (
    "Read issue 1 of the issue tracker with your tools. Find its cause in calc.sh, without "
    "changing any file. Then comment on issue 1 with the cause and the fix, in two sentences."
)
"""The task of the agent: an issue to triage, read and answered through the tools of the tracker."""

AGENT_DEADLINE = 300.0
"""How long the agent may take, in seconds."""


async def main() -> None:
    """Has Kiro triage issue #1 of the tracker of the host, and reads its comment."""
    # 1. Connect to the daemon of the current user.
    # `connect` finds the socket of `sandboxd` and checks the API version it speaks: a daemon
    # the library was not audited on is refused here, before anything is created.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Get the kit of the agent, `kiro`, published as `docker.io/sbx/kiro:latest`.
    # The kit cache of the client forges its package without the `sbx` CLI on first use.
    # `KitPackage.agent` is the agent the kit declares: its program and its run options.
    package = await client.package(AGENT.value)
    kit_agent = package.agent
    if kit_agent is None:
        raise SystemExit(f"error: the {AGENT.value} kit declares no agent program")
    print(f"the {AGENT.value} kit of {package.kit_refs[0]} is ready", file=sys.stderr)

    # 3. Open the tracker of the run, holding issue #1, and describe its server.
    # The server is this very script: `sbx` starts it on the host, for each sandbox that loads
    # it, with `mcp-serve --tracker FILE`, and it serves the issues kept in that file. Its name
    # is unique to the run, as the name of the sandbox is.
    name = fastsandbox.unique_name(f"example-{AGENT.value}")
    server = f"{name}-tracker"
    tracker = open_tracker(name)
    command = [sys.executable, str(SCRIPT), mcp.SERVE_ARG, mcp.TRACKER_ARG, str(tracker)]

    # 4. Ask the MCP policy of the daemon whether the server may be registered.
    # The daemon answers as `sbx mcp add` asks before it registers a server: a refused server
    # ends the run here, before anything is registered or created.
    check = await client.mcp.check_registration(McpServerCheck.local(server, command))
    if not check.allowed:
        raise SystemExit(f"error: the MCP policy of the daemon refuses the server {server}")

    # 5. Register the server on the host, then run the agent in a sandbox that loads it.
    # The registry of MCP servers is a file of the `sbx` CLI, not of the daemon: `mcp.registered`
    # registers the command with `sbx mcp add`, and removes it with `sbx mcp rm` when the block
    # ends, after the sandbox is deleted, whatever happens, Ctrl-C included.
    async with mcp.registered(server, command):
        run = await run_agent(client, package, kit_agent, name, server)
    for line in run.stdout.splitlines():
        if (summary := summarize(line.encode())) is not None:
            print(summary, end="", file=sys.stderr, flush=True)
    if not run.ok:
        raise SystemExit(f"error: the agent exited with code {run.exit_code}")

    # 12. Read the tracker: the comment of the agent is the result.
    # The program decides, not the agent: the comment can only be in the tracker if the agent
    # called `comment_issue`, a tool of the host, from its sandbox.
    [issue] = [issue for issue in mcp.read_tracker(tracker) if issue["id"] == 1]
    if not issue["comments"]:
        raise SystemExit("error: issue #1 got no comment: the agent did not use the tracker")
    for comment in issue["comments"]:
        print(f"#1 {issue['title']}: {comment}")
    print("the agent triaged issue #1 through the tracker of the host", file=sys.stderr)


async def run_agent(
    client: Client, package: KitPackage, kit_agent: KitAgent, name: str, server: str
) -> AgentRun:
    """Runs the agent on the prompt in a sandbox whose gateway serves `server`, then deletes it.

    Steps 6 to 11 of the example.

    Returns:
        What the agent did: its exit code and its output.
    """
    # 6. Check that the key of the agent is in the environment.
    # Kiro reads its key in clear: `sbx` knows no service for it, so no proxy can hold it in its
    # place. `AgentRunner` gives the agent the variables of `Agent.KIRO.forwarded_env` found in
    # the environment of this program, `KIRO_API_KEY`, for its run alone: the key is visible
    # inside the sandbox while the agent runs.
    if not any(os.environ.get(env) for env in AGENT.forwarded_env):
        raise SystemExit(f"error: Kiro needs its key in {', '.join(AGENT.forwarded_env)}")

    # 7. Create the sandbox, and keep it running.
    # Used as `async with`, the creation deletes the sandbox when the block ends, whatever
    # happens: the gateway of the sandbox goes with it, before step 5 removes the registration.
    request = package.request(name)
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(kit=package, request=request)
    async with creation as sandbox, sandbox.running():
        # 8. Say which credentials the daemon withholds, and say how the key reaches the agent.
        if creation.created and creation.created.withheld:
            withheld = ", ".join(creation.created.withheld)
            print(f"the daemon withholds the credentials of the kit: {withheld}", file=sys.stderr)
        print("KIRO_API_KEY goes to the agent with its run, in clear", file=sys.stderr)

        # 9. Copy the project into the sandbox: the code the issue is about.
        await sandbox.exec(["mkdir", "-p", WORKDIR], check=True)
        for file_name, text in project.task_files().items():
            await sandbox.write_file(f"{WORKDIR}/{file_name}", text)

        # 10. Load the tracker into the gateway of the sandbox.
        # The gateway starts the registered server on the host, with its command, and relays its
        # tools to the agent. Loading the server is all the program does: the agent finds the
        # tools of the tracker among its own.
        await sandbox.load_mcp_server(server)
        print(f"tracker {server} loaded into the gateway of the sandbox", file=sys.stderr)

        # 11. Run the agent on the issue, without a terminal, and wait for it.
        # `AgentRunner.prompt` runs the command of the profile of the agent (`Agent.headless`) in
        # `working_dir`, with no terminal and its input closed, and returns its exit code and its
        # output once it exits. The deadline bounds the wait.
        runner = AgentRunner(sandbox, AGENT, kit_agent)
        print(f"running {shlex.join(runner.command(PROMPT))}", file=sys.stderr)
        run = await runner.prompt(PROMPT, working_dir=WORKDIR, timeout=AGENT_DEADLINE)
    print(f"sandbox {name} deleted", file=sys.stderr)
    return run


def open_tracker(name: str) -> Path:
    """The file of the tracker of the run `name`, written now with issue #1 alone."""
    tracker = TRACKERS / f"{name}.json"
    mcp.seed_tracker(tracker)
    return tracker


if __name__ == "__main__":
    # `sbx` starts this script as the MCP server of the examples, with `mcp-serve`: it then
    # serves its tools on its standard input and output, which carry the MCP session, and does
    # nothing else. The server runs an event loop of its own, so this comes before
    # `fastsandbox.run`, and nothing else may write to standard output.
    if not mcp.serve_if_requested():
        # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
        # `async with` blocks above delete the sandbox, then remove the registration.
        fastsandbox.run(main())
