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

The same spec serves every sandbox of a job; it holds nothing secret, the values of the keys
being given at launch.

What the example does:

1. It connects to the daemon.
2. It serves the MCP tools of the examples on a loopback port of the host.
3. It writes the project on the host: a small calculator whose `sub` is wrong, and a pristine
   copy to compare with afterwards.
4. It describes the sandbox: the `claude` kit, the project as its workspace, the copy read-only,
   the tools, a network refusal, and the keys of the agent.
5. It reads the values of the keys the environment holds.
6. It launches the sandbox.
7. It gives the tools the token the launch drew for the sandbox.
8. It runs the tests of the project, which fail.
9. It runs the agent the kit declares, without a terminal.
10. It checks the work without trusting the agent: the tests after, the diff against the copy,
    the hosts the sandbox reached, and the requests the tools received with the token of the
    sandbox; then it shuts the lease down.

With `ANTHROPIC_API_KEY` in the environment, the agent uses that key, through the proxy;
without it, the credential the daemon holds for its kit, a subscription for instance. It needs
the MCP SDK of the `examples` dependency group, which `uv run` installs, and no `sbx` CLI. The
sandbox goes with its network rules and its key when the example ends, on an error or Ctrl-C
too; the project stays on the host, under `examples/target/automation/`, as the agent left it.

Run it with:

    just example blueprint
"""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING, BinaryIO, Literal

import fastsandbox
from common import mcp
from common.project import write_project
from common.summary import summarize
from fastsandbox import Agent, Keys, McpServer, SandboxSpec
from fastsandbox.models import AttachSpec, Workspace

if TYPE_CHECKING:
    from fastsandbox import Lease, Sandbox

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

AGENT_DEADLINE = 15 * 60.0
"""How long the agent may work on the task, in seconds."""

EXIT_TIMEOUT = 30.0
"""How long the exit code of the agent is awaited once its output has ended, in seconds."""


async def main() -> None:
    """Launches the sandbox of the task from its spec, runs the agent, and checks its work."""
    # 1. Connect to the daemon of the current user.
    # `fastsandbox.connect` finds the socket of `sandboxd` and checks that the daemon speaks an
    # API version this release of the library was audited on, before anything else is sent.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Serve the tools of this program on the host.
    # `mcp.HttpServer` serves the tools of the examples (`sum`, `echo`, `host_time`) over
    # streamable HTTP on a loopback port of the host, to the requests carrying its bearer token
    # only. The port is part of the mixin the launch composes in: `mcp.PORT`, the same at every
    # run, keeps the kit of the spec the same from one run to the next. The token of the sandbox
    # is drawn at launch (step 6): until step 7 the server holds a dummy one, and refuses every
    # request. It stops when its block ends.
    async with mcp.HttpServer(mcp.dummy_token(), port=mcp.PORT) as tools:
        print(f"step 2: the MCP tools listen on {tools.url}", file=sys.stderr)

        # 3. Write the project the agent works on, on the host.
        # `write_project` copies the task of `common/task/`, a calculator in POSIX shell whose
        # `sub` adds, twice under `examples/target/automation/<run>/`: the project the agent
        # fixes, and a pristine copy the program compares with afterwards. It returns their real
        # paths, since a workspace is mounted at its own path. The copies run in a thread, so
        # that the event loop keeps serving the tools meanwhile.
        name = fastsandbox.unique_name("blueprint")
        project, original = await asyncio.to_thread(write_project, name)
        print(f"step 3: the project is written to {project}", file=sys.stderr)

        # 4. Describe the sandbox.
        # A `SandboxSpec` is the whole sandbox as data, all it receives but its name and the
        # values of its keys: each method returns a new spec, and nothing reaches the daemon
        # before the launch. Each line is a need of the task; the comments say what the launch
        # does with it.
        spec = (
            # The kit of Claude Code, resolved as `sbx create claude` resolves it: the launch
            # forges it from its published image, without the `sbx` CLI, and the profile of the
            # agent says which keys it takes and how it runs a prompt.
            SandboxSpec.agent(Agent.CLAUDE)
            # The project, bind-mounted read-write at its own path as the workspace: the agent
            # changes the files of the host, and nothing has to be copied back.
            .with_workspace(project)
            # The pristine copy, mounted read-only: the program compares with it, and the agent
            # cannot alter it.
            .with_mount(Workspace(dir=original, read_only=True))
            # The tools of this program. The launch registers them in Claude Code, through a
            # mixin it generates (`/kits/docker-sandbox-mcp-claude`), at
            # `http://host.docker.internal:<port>/mcp`, which the proxy of the sandbox forwards
            # to the loopback of the host. It draws a random token for this sandbox, which the
            # agent sends in its requests and `Lease.mcp_token` gives to the program: the
            # sandbox holds that token, so it is its own, and tells it apart from every other
            # process of the host. Nothing is registered with `sbx`.
            .with_mcp(McpServer.host(TOOLS, tools.port))
            # A host refused from the creation of the sandbox, its install commands included:
            # the launch writes the rule into a mixin of the kit (`/kits/docker-sandbox-network`),
            # and the rule goes with the sandbox. A refusal wins over any allowance.
            .with_network_deny(DENIED)
            # The keys the agent takes, as its profile says (`ANTHROPIC_API_KEY` for claude),
            # each optional: the spec says where each goes, never its value. The launch turns a
            # key given a value into a proxied key: the sandbox holds a placeholder, which the
            # proxy replaces with the key in the requests to the hosts of its service.
            .with_agent_keys()
        )
        print("step 4: the sandbox is described", file=sys.stderr)

        # 5. Read the values of the keys from the environment of the program.
        # `Keys.from_env` reads the variable of each key of the spec; one unset or empty gives no
        # value, which an optional key does without: the launch leaves it out, and the agent
        # relies on the credential the daemon holds for its kit. The values stay in the native
        # extension: `keys.envs` names the variables given one, and nothing reads a value back.
        keys = Keys.from_env(spec)
        if keys.envs:
            print(f"step 5: keys read from {', '.join(keys.envs)}", file=sys.stderr)
        else:
            print(
                "step 5: no key in the environment: the agent relies on the credential the "
                "daemon holds",
                file=sys.stderr,
            )

        # 6. Launch the sandbox.
        # One call does what the `agent-*-automation` examples do by hand, in this order: check
        # the spec and the values of its keys against the rules of a launch and the kit policy
        # of the daemon, before anything is created; forge the kit, with the mixins the spec
        # generates; draw the token of the tools; prepare a proxied key for each key given a
        # value; create the sandbox; start it, holding a session, apply its HTTP rules and push
        # its keys to the proxy. A failure once the sandbox exists removes it (`LaunchError`),
        # and a launch abandoned on the way, by Ctrl-C, still removes what it created.
        # The `Lease` it gives owns the sandbox. Leaving the `async with` shuts it down, on an
        # error or Ctrl-C too: its session closes, and the sandbox the launch created is
        # removed, by its identifier, with its network rules and its keys, which belong to it.
        # Nothing of the launch outlives the block: only the project stays, on the host.
        print(f"step 6: launching sandbox {name}", file=sys.stderr)
        async with spec.launch(client, name, keys) as lease:
            # A kit declares the credential of its agent (`anthropic` for claude), and the
            # daemon may withhold it: the proxy then injects nothing for that service.
            if lease.report.withheld:
                print(
                    f"the daemon withholds the credentials of: {', '.join(lease.report.withheld)}",
                    file=sys.stderr,
                )

            # 7. Give the tools the token the launch drew for this sandbox.
            # From now on the tools answer the agent of this sandbox, and nobody else.
            token = lease.mcp_token(TOOLS)
            if token is None:
                raise SystemExit("error: the launch drew no token for the tools of the host")
            tools.rotate_token(token)
            print("step 7: the tools take the token of the sandbox", file=sys.stderr)

            # 8. Run the tests of the project before the agent: they fail, that is the task.
            # `lease.sandbox` is the sandbox, with the whole client: the tests run in it, in the
            # workspace, which is the project of the host.
            before = await lease.sandbox.exec(["sh", "test.sh"], working_dir=project)
            print(f"step 8: tests before the agent: exit code {before.exit_code}", file=sys.stderr)

            # 9. Run the agent on the task.
            await run_agent(lease, project)

            # 10. Check the work.
            await check(lease, tools, project, original)
            print(
                f"shutting down sandbox {name}: it goes, with its rules and its key",
                file=sys.stderr,
            )


async def run_agent(lease: Lease, project: str) -> None:
    """Step 9: runs the agent the kit declares on the project, without a terminal."""
    # The command comes from the profile of the agent (`Agent.headless`): its program and the
    # options its sessions start it with, from its kit (`lease.agent`), then the prompt, and
    # the options with which it writes every step as a JSON event and exits.
    kit_agent = lease.agent
    if kit_agent is None:
        raise SystemExit("error: the kit declares no agent")
    headless = Agent.CLAUDE.headless(kit_agent, PROMPT)
    if headless is None:
        raise SystemExit("error: the agent runs no prompt without a terminal")
    print("step 9: the agent works on the task", file=sys.stderr)

    # The agent runs in the project, under a deadline: one that cannot log in, for instance,
    # would wait forever.
    spec = AttachSpec(cmd=list(headless.command), working_dir=project)
    try:
        async with asyncio.timeout(AGENT_DEADLINE):
            code = await relay(lease.sandbox, spec, headless.output)
    except TimeoutError:
        raise SystemExit("error: the agent did not finish within its deadline") from None
    print(f"the agent exited with code {code}", file=sys.stderr)


async def relay(sandbox: Sandbox, spec: AttachSpec, output: Literal["jsonl", "text"]) -> int:
    """Runs `spec` in `sandbox` without a terminal, relays its output, and returns its exit code.

    Text is relayed as it is; JSON lines are summarized one by one (`summarize`). Standard
    error goes to standard error.
    """
    # `attach` starts the command and streams its output as it comes; without a terminal,
    # standard output and standard error come apart. Nothing is typed: closing the input keeps
    # the agent from waiting for it.
    session = await sandbox.attach(spec)
    await session.close_stdin()
    pending = b""
    async for chunk in session:
        if chunk.stream != "stdout":
            write_now(sys.stderr.buffer, chunk.data)
        elif output == "text":
            write_now(sys.stdout.buffer, chunk.data)
        else:
            # A chunk may end in the middle of an event: the last, incomplete line waits for
            # the next chunk.
            pending += chunk.data
            *lines, pending = pending.split(b"\n")
            for line in lines:
                if (summary := summarize(line)) is not None:
                    write_now(sys.stdout.buffer, summary.encode())
    if (summary := summarize(pending)) is not None:
        write_now(sys.stdout.buffer, summary.encode())
    # The output ends when the agent closes it; its exit code follows.
    return await session.wait(EXIT_TIMEOUT)


def write_now(stream: BinaryIO, data: bytes) -> None:
    """Writes `data` to `stream` at once, after what `print` buffered."""
    sys.stdout.flush()
    sys.stderr.flush()
    stream.write(data)
    stream.flush()


async def check(lease: Lease, tools: mcp.HttpServer, project: str, original: str) -> None:
    """Step 10: checks the work of the agent, without trusting what it says."""
    print("step 10: checking the work", file=sys.stderr)
    sandbox = lease.sandbox

    # The tests of the project decide, not what the agent says.
    after = await sandbox.exec(["sh", "test.sh"], working_dir=project)
    print(after.stdout, end="")

    # What the agent changed, against the copy it could not touch.
    diff = await sandbox.exec(["diff", "-ru", original, project])
    print(f"changes made by the agent:\n{diff.stdout}")

    # Where the sandbox went, as its proxy saw it: the network log of the daemon, kept to the
    # entries of this sandbox. The refused host of the spec shows there if the agent tried it.
    log = (await sandbox.client.policy.log()).for_sandbox(sandbox.name)
    for host in log.allowed_hosts:
        print(f"network: reached {host.host} ({host.count_since} times)", file=sys.stderr)
    for host in log.blocked_hosts:
        print(f"network: refused {host.host} ({host.count_since} times)", file=sys.stderr)

    # The tools of the host saw the agent, with the token of this sandbox.
    print(
        f"the tools of the host received {tools.authorized} requests with the token of the "
        f"sandbox, {tools.refused} without"
    )

    # What the launch did: the kits of the sandbox, the generated mixins included; its network
    # rules, with a warning when the global policy of the daemon allows every host, so that an
    # allowance restricts nothing; where each key goes, and the keys left out, with the reason;
    # the MCP servers registered in the agent; the credentials the daemon withholds. It never
    # holds the value of a key or of a token, so it can go to a log.
    print(f"the report of the launch: {lease.report.model_dump_json()}")

    if not after.ok:
        raise SystemExit("error: the tests still fail after the agent")
    if tools.authorized == 0:
        raise SystemExit("error: the agent never called the tools of the host")
    print("the task is done: the tests pass, and the agent used the tools of the host")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above shut the lease down, which removes the sandbox, its network
    # rules and its key, then stop the tools, on the way out.
    fastsandbox.run(main())
