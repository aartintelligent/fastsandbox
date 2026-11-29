"""An agent task: Claude Code fixes a project in a sandbox, with tools of this program at hand.

`@app.agent("claude", ...)` declares a task whose sandbox runs a coding agent. Each run launches
a sandbox from the kit of the agent, forged without the `sbx` CLI, and gives it what the task
declares: the project as its workspace, a pristine copy read-only, the MCP tools this program
serves on the host, a network refusal, and the key of the agent, which goes to the proxy of that
sandbox only. The task drives the agent through `ctx.agent`, then checks its work itself: what an
agent says of its work is not a result, the tests of the project are.

The tools are the MCP server of the examples, served over HTTP on a loopback port of the host.
The launch registers it in Claude Code, at `host.docker.internal`, with a token drawn for this
sandbox, which `ctx.mcp_token` gives the task: the server accepts that token, and refuses every
other request, so that it serves this run and nothing else.

What the example does:

1. It says which key the agent takes, and whether the environment holds it.
2. It serves the tools on the host, refusing every request until a run gives its token.
3. It declares the application, once the tools listen: their port is part of the task.
4. It writes the project on the host: a calculator whose `sub` adds, and a copy of it.
5. It runs the task: Claude Code fixes the project and calls a tool; the tests, the diff against
   the copy and the requests the tools received decide.

It needs Docker Sandboxes running for the current user, and a credential for Claude Code: it
runs the agent for real, unattended, and takes a few minutes. With `ANTHROPIC_API_KEY` in the
environment, the agent uses that key, through the proxy: the sandbox holds a placeholder.
Without it, the credential the daemon holds for the kit of the agent applies, a subscription for
instance; one the daemon withholds makes the run log a warning on the logger of the task, since
the agent would fail later without saying why. The project stays on the host, under
`examples/target/automation/`, as the agent left it.

Run it with:

    just example app-agent
"""

from __future__ import annotations

import asyncio
import os

# FastSandbox reads the annotations of a task when it is declared: the types they name are
# imported for real, not for type checking alone.
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel

import fastsandbox
from common import mcp
from common.project import write_project
from common.summary import summarize
from fastsandbox import Agent, Context, FastSandbox, McpServer, Mounted, Network, WorkspaceDir

TOOLS = "example-tools"
"""The name Claude Code knows the tools of this program under."""

DENIED = "*.pastebin.com"
"""Hosts the sandbox may not reach, whatever else allows them."""

AGENT_TIMEOUT = "15m"
"""The deadline of the run of the agent."""

PROMPT = (
    "The test suite of this project fails: run `sh test.sh` to see it. Fix the bug in calc.sh "
    "so that every test passes, without changing test.sh. Then call the `sum` tool of the "
    f"{TOOLS} MCP server with a = 2 and b = 3, and check that `sh calc.sh add 2 3` prints "
    "the same number. Summarize the fix in one sentence."
)
"""The task: fix the project, then use a tool of this program, so that the agent reaches it."""


class Outcome(BaseModel):
    """The work of the agent, as the task checked it.

    Attributes:
        exit_code: The exit code of the agent.
        transcript: What the agent wrote on its standard output, one JSON event per line.
        failed_before: Whether the tests failed before the agent.
        passed: Whether they pass after it.
        tests: The output of the tests after the agent.
        diff: What the agent changed, against the copy it could not touch.
        authorized: The requests the tools received with the token of the sandbox.
        refused: The requests they refused.
        keys: Where the keys of the launch go, never their values.
        holds_key: Whether the sandbox holds the key of the environment itself.
    """

    exit_code: int
    transcript: str
    failed_before: bool
    passed: bool
    tests: str
    diff: str
    authorized: int
    refused: int
    keys: list[str]
    holds_key: bool


def declare(tools: mcp.HttpServer) -> FastSandbox:
    """The application and its agent task, declared once `tools` listens.

    The port of a server of the host is part of the declaration of a task
    (`McpServer.host(name, port)`), and the server of the examples takes a free port when
    `mcp.PORT` is taken: the application is declared once it listens. An application whose
    server always listens on its port is declared at the top of its module, as any other.
    """
    app = FastSandbox("app-agent")

    # `@app.agent` takes the agent first, then the options of `@app.task`. The kit is the kit
    # of the agent, `claude`. `mcp` registers the tools in Claude Code at the creation of the
    # sandbox, by a mixin the launch composes in, and allows their host; nothing is registered
    # with the daemon or written on the host. `network` adds a refusal to the rules of the
    # sandbox; the hosts the kit of the agent declares, `api.anthropic.com` among them, are
    # allowed from its creation, and a refusal that covered the host of a key of the agent would
    # fail the run before anything is created.
    # `max_concurrency=1`: the tools accept one token at a time, so the runs go one by one.
    @app.agent(
        "claude",
        mcp=[McpServer.host(TOOLS, tools.port)],
        network=Network.deny(DENIED),
        timeout="20m",
        max_concurrency=1,
    )
    async def fix_calculator(
        ctx: Context,
        project: Annotated[Path, WorkspaceDir()],
        original: Annotated[Path, Mounted(read_only=True)],
    ) -> Outcome:
        """Has Claude Code fix the calculator, then checks its work with the tests."""
        # The token the launch drew for the tools in this sandbox, which the sandbox holds in
        # the variable Claude Code sends as its bearer: from now on, the tools answer this run.
        tools.rotate_token(ctx.mcp_token(TOOLS))
        workdir = str(project.resolve())
        before = await ctx.sandbox.exec(["sh", "test.sh"], working_dir=workdir)
        # One unattended run of the agent, as its profile and its kit say: for Claude Code,
        # `claude --dangerously-skip-permissions -p <prompt> --output-format stream-json
        # --verbose`, which edits files and runs commands without asking, as the sandbox makes
        # safe. `ctx.agent.stream(PROMPT, working_dir=workdir)` would run the same command and
        # yield each event as it comes, for a task that follows the agent while it works; the
        # timeout of the task bounds it, as it has none of its own.
        run = await ctx.agent.prompt(PROMPT, timeout=AGENT_TIMEOUT, working_dir=workdir)
        # The agent says the tests pass; the tests decide, run again by the task.
        after = await ctx.sandbox.exec(["sh", "test.sh"], working_dir=workdir)
        diff = await ctx.sandbox.exec(["diff", "-ru", str(original.resolve()), workdir])
        # The variable of the key holds a placeholder, which the proxy replaces with the key in
        # the requests to the hosts of its service.
        value = os.environ.get("ANTHROPIC_API_KEY")
        held = await ctx.sandbox.exec(["printenv", "ANTHROPIC_API_KEY"])
        report = ctx.lease.report
        return Outcome(
            exit_code=run.exit_code,
            transcript=run.stdout,
            failed_before=not before.ok,
            passed=after.ok,
            tests=after.stdout,
            diff=diff.stdout,
            authorized=tools.authorized,
            refused=tools.refused,
            keys=[f"{key.env} for {', '.join(key.hosts)}" for key in report.keys],
            holds_key=value is not None and held.stdout.strip() == value,
        )

    return app


async def main() -> None:
    """Runs the example."""
    # 1. Say which key the agent takes. The profile of each agent names the keys it takes and
    # the variables they are read from, `ANTHROPIC_API_KEY` for Claude Code. An agent task reads
    # them from the environment of this program when a run launches its sandbox, and gives them
    # to the proxy of that sandbox only.
    for key in Agent.CLAUDE.keys:
        found = next((env for env in key.env if os.environ.get(env)), None)
        where = f"from {found}" if found else "not in the environment"
        print(f"step 1: the agent takes the {key.service} key, {where}")
        if found is None:
            print("  the credential the daemon holds for the kit of the agent applies instead")

    # 2. Serve the tools on the host. The server checks a bearer token in every request: the
    # dummy one it starts with is given to nobody, so it refuses everything until a run gives
    # it the token of its sandbox. It listens on `mcp.PORT`, the same at every run: the port is
    # part of the mixin that registers the tools in the agent, and so of the kit images the
    # daemon assembles for it, which the next run then reuses.
    async with mcp.HttpServer(mcp.dummy_token(), port=mcp.PORT) as tools:
        print(f"step 2: the MCP tools listen on {tools.url}")

        # 3. Declare the application, now that the port of the tools is known.
        app = declare(tools)
        task = app.get_task("fix_calculator")
        print(f"step 3: the task {task.name} runs {task.agent}, with the tools on {tools.port}")

        # 4. Write the project on the host: the workspace the agent changes, mounted read-write
        # at its own path, and a pristine copy, mounted read-only, to compare with afterwards.
        run = fastsandbox.unique_name("app-agent")
        project, original = await asyncio.to_thread(write_project, run)
        print(f"step 4: the project is written to {project}")

        # 5. Run the task. The launch forges the kit of the agent on first use, checks the spec
        # against the daemon, draws the token of the tools, gives the key to the proxy, and
        # creates the sandbox; it is removed at the end of the run, on an error or Ctrl-C too.
        print("step 5: the agent works on the project, for a few minutes")
        outcome: Outcome = await app.run("fix_calculator", project=project, original=original)
    report(outcome)


def report(outcome: Outcome) -> None:
    """Step 5, continued: what the agent did, and the checks that decide."""
    for line in outcome.transcript.splitlines():
        if summary := summarize(line.encode()):
            print(f"  {summary}", end="")
    print(f"the agent exited with code {outcome.exit_code}")
    print(f"the tests after the agent:\n{outcome.tests}", end="")
    print(f"changes made by the agent:\n{outcome.diff}", end="")
    print(f"the keys of the launch: {', '.join(outcome.keys) or 'none'}")
    print(
        f"the tools received {outcome.authorized} requests with the token of the sandbox, "
        f"{outcome.refused} without"
    )
    if outcome.holds_key:
        raise SystemExit("error: the sandbox holds the key itself, not a placeholder")
    if not outcome.failed_before or not outcome.passed:
        raise SystemExit("error: the tests do not go from failing to passing")
    if outcome.authorized == 0:
        raise SystemExit("error: the agent never called the tools of the host")
    print("the task is done: the tests pass, and the agent used the tools of the host")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, the run
    # removes its sandbox and the tools stop on the way out. The project stays on the host.
    fastsandbox.run(main())
