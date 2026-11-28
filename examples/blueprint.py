"""An agentic task in a sandbox, described in a few lines, then checked by the program.

Claude Code fixes a project whose tests fail, with a tool of this program at hand, and the
program checks its work.

Why a spec. Running an agent on a task in a sandbox takes a lot of plumbing when it is done by
hand, as the `agent-*-automation` examples do: forge the kit of the agent, create the sandbox
with the right variables, keep a session open so that it runs, give the API key to the proxy so
that the sandbox never holds it, register the MCP servers in the agent with a token of their
own, scope the network, and remove it all when the work is done or fails. A `SandboxSpec` says
what the sandbox needs, and `SandboxSpec.launch()` does all of that in one call:

- the kit is forged from its published image, without the `sbx` CLI;
- the API key reaches the agent through the proxy alone: the sandbox holds a placeholder;
- an MCP server of the host gets a random token, drawn for this sandbox and this run;
- the network rules come with the sandbox and go with it;
- everything is checked before anything is created, and a launch that fails half-way removes
  what it created;
- the `Lease` it gives owns the sandbox: shutting it down leaves nothing behind.

What the example does:

1. It serves the MCP tools of the examples on a loopback port of the host.
2. It writes the project on the host: a small calculator whose `sub` is wrong, and a pristine
   copy to compare with afterwards.
3. It describes the sandbox: the `claude` kit, the project as its workspace, the copy read-only,
   the tools, a network refusal, and the keys of the agent the environment holds.
4. It launches the sandbox, and runs the agent the kit declares, without a terminal.
5. It checks the work without trusting the agent: the tests before and after, the diff against
   the copy, and the requests the tools received with the token of the sandbox.

The project stays on the host, under `examples/target/automation/`. With `ANTHROPIC_API_KEY` in
the environment, the agent uses that key, through the proxy; without it, the credential the
daemon holds for its kit, a subscription for instance.

    just example blueprint
"""

from __future__ import annotations

import asyncio
import sys

import common
import fastsandbox
from common import automation, mcp
from fastsandbox import Agent, Keys, Lease, McpServer, SandboxSpec
from fastsandbox.models import AttachSpec, Workspace

TOOLS = "example-tools"
"""The name the agent knows the tools of this program under."""

DENIED = "*.pastebin.com"
"""A host the sandbox may not reach, whatever else allows it."""

PROMPT = (
    "The test suite of this project fails: run `sh test.sh` to see it. Fix the bug in calc.sh "
    "so that every test passes, without changing test.sh. Then call the `sum` tool of the "
    "example-tools MCP server with a = 2 and b = 3, and check that `sh calc.sh add 2 3` prints "
    "the same number. Summarize the fix in one sentence."
)
"""The task: fix the project, then use a tool of this program, so that the agent reaches it."""


async def main() -> None:
    """Runs the example."""
    client = await common.connect()
    # Step 1: the tools of the program, served on the host. They refuse every request until
    # they know the token of the sandbox, drawn at launch.
    async with mcp.HttpServer(mcp.dummy_token()) as tools:
        print(f"step 1: the MCP tools listen on {tools.url}", file=sys.stderr)

        # Step 2: the project the agent works on, on the host.
        name = fastsandbox.unique_name("blueprint")
        project, original = await asyncio.to_thread(automation.write_project, name)
        print(f"step 2: the project is written to {project}", file=sys.stderr)

        # Step 3: the sandbox, described.
        spec, keys = describe(project, original, tools.port)
        print("step 3: the sandbox is described", file=sys.stderr)

        # Step 4: the launch. One call forges the kit, checks the spec against the daemon,
        # draws the token of the tools, gives the key to the proxy, creates and starts the
        # sandbox; leaving the block shuts the lease down, on an error or Ctrl-C too.
        print(f"step 4: launching sandbox {name}", file=sys.stderr)
        async with spec.launch(client, name, keys) as lease:
            await work(lease, tools, project, original)
            print(f"shutting down sandbox {name}: it goes, with its rules and its key")


def describe(project: str, original: str, tools_port: int) -> tuple[SandboxSpec, Keys]:
    """Step 3: the sandbox of the task, and the values of its keys.

    Each line of the spec is a need of the task; the comments say what the launch does with it.
    """
    spec = (
        SandboxSpec.agent(Agent.CLAUDE)
        # The project, mounted read-write at its own path: the agent changes the files of the
        # host, and nothing has to be copied back.
        .with_workspace(project)
        # The pristine copy, read-only: the program compares with it, the agent cannot alter it.
        .with_mount(Workspace(dir=original, read_only=True))
        # The tools of this program, registered in Claude Code at `host.docker.internal`, with a
        # token drawn for this sandbox, which `Lease.mcp_token` gives to the program.
        .with_mcp(McpServer.host(TOOLS, tools_port))
        # A host refused from the creation of the sandbox, its install commands included.
        .with_network_deny(DENIED)
        # The keys the agent takes, as its profile says (`ANTHROPIC_API_KEY` for claude), each
        # optional: the spec says where each goes, never its value.
        .with_agent_keys()
    )
    # The values, from the environment of the program, at launch only.
    keys = Keys.from_env(spec)
    if not keys.envs:
        print(
            "no key in the environment: the agent relies on the credential the daemon holds",
            file=sys.stderr,
        )
    return spec, keys


async def work(lease: Lease, tools: mcp.HttpServer, project: str, original: str) -> None:
    """Runs the task in the sandbox of `lease`, then checks the work."""
    # The token the launch drew for the tools of this sandbox: from now on, the tools answer
    # the agent of this sandbox, and nobody else.
    token = lease.mcp_token(TOOLS)
    if token is None:
        raise common.ExampleError("the launch draws a token for a server of the host")
    tools.rotate_token(token)
    before = await automation.tests(lease.sandbox, project)
    print(f"tests before the agent: exit code {before.exit_code}", file=sys.stderr)
    await run_agent(lease, project)
    await check(lease, tools, project, original)


async def run_agent(lease: Lease, project: str) -> None:
    """Step 4, the task: the agent of the kit, run without a terminal on the project."""
    # The command comes from the profile of the agent: its program and the options its
    # sessions start it with, from its kit, then the prompt and every step as a JSON event.
    kit_agent = lease.agent
    if kit_agent is None:
        raise common.ExampleError("the kit declares no agent")
    headless = Agent.CLAUDE.headless(kit_agent, PROMPT)
    if headless is None:
        raise common.ExampleError("the agent runs no prompt without a terminal")
    print("step 4: the agent works on the task", file=sys.stderr)
    spec = AttachSpec(cmd=list(headless.command), working_dir=project)
    try:
        async with asyncio.timeout(automation.AGENT_DEADLINE):
            code = await automation.run_agent(lease.sandbox, spec, headless.output)
    except TimeoutError:
        raise common.ExampleError("the agent did not finish within its deadline") from None
    print(f"the agent exited with code {code}", file=sys.stderr)


async def check(lease: Lease, tools: mcp.HttpServer, project: str, original: str) -> None:
    """Step 5: the work of the agent, checked by the program itself."""
    print("step 5: checking the work", file=sys.stderr)
    sandbox = lease.sandbox
    # The tests of the project decide, not what the agent says.
    after = await automation.tests(sandbox, project)
    print(after.stdout, end="")
    # What the agent changed, against the copy it could not touch.
    diff = await sandbox.exec(["diff", "-ru", original, project])
    print(f"changes made by the agent:\n{diff.stdout}")
    # Where the sandbox went, as its proxy saw it.
    await automation.report_network(sandbox)
    print(
        f"the tools of the host received {tools.authorized} requests with the token of the "
        f"sandbox, {tools.refused} without"
    )
    # What the launch did; it never holds a key or a token, so it can go to a log.
    print(f"the report of the launch: {lease.report.model_dump_json()}")
    common.expect(after.ok, "the tests still fail after the agent")
    common.expect(tools.authorized > 0, "the agent never called the tools of the host")
    print("the task is done: the tests pass, and the agent used the tools of the host")


if __name__ == "__main__":
    common.main(main)
