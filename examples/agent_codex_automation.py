"""Codex run unattended: one prompt, no terminal, a check that does not trust it.

The example writes a small project whose test suite fails under
`examples/target/automation/`, mounts it as the workspace of a throw-away
sandbox, runs the agent in its non-interactive mode with the prompt on the
files of the host, then runs the tests again and shows the diff and the hosts
the agent reached. A prompt given on the command line replaces the default
task. It exits with an error when the tests still fail.

This is the flow of a runner that gives tasks to an agent (fix a failing
build, review a change, migrate a code base), written by hand with the client;
the `blueprint` example runs the same kind of task from a `SandboxSpec`, in
one call.

The command comes from the documentation of the agent
(https://learn.chatgpt.com/docs/non-interactive-mode); it is the `codex`
profile of `fastsandbox.Agent` (`Agent.headless`), whose program comes from the
kit itself (`codex` when it names none), followed by options of its own in
place of the run options of the kit:

    codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --json <prompt>

`exec` runs one prompt and exits; the approvals and the sandbox of Codex are
off, since the Docker sandbox isolates it, `--skip-git-repo-check` lets it work
in a project that is no Git repository, and `--json` reports every step: the
example prints a summary of each event as it comes.

Credentials, required since nobody can log in: `OPENAI_API_KEY` or
`CODEX_API_KEY`. The key reaches the agent through the proxy of the sandbox
alone, as a placeholder. A secret stored with `sbx secret set` serves as well.

It needs no `sbx` CLI: the kit is forged through the socket. The sandbox is
removed when the example ends; the project stays on the host, under
`examples/target/automation/<run>/calc`, as the agent left it.

Run it with:

    just example agent-codex-automation
    just example agent-codex-automation "Add a div operation to calc.sh, with its tests"
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shlex
import sys
from typing import TYPE_CHECKING, BinaryIO

import fastsandbox
from common.project import DEFAULT_PROMPT, write_project
from common.summary import summarize
from fastsandbox import Agent, ProxiedKey, Workspace
from fastsandbox.exceptions import InvalidRequestError

if TYPE_CHECKING:
    from fastsandbox import Headless, Sandbox

AGENT = Agent.CODEX
"""The agent of the example: Codex, run by the published `codex` kit."""

AGENT_DEADLINE = 15 * 60.0
"""How long the agent may work on the task, in seconds."""

EXIT_TIMEOUT = 30.0
"""How long the exit code of the agent is awaited once its output has ended, in seconds."""


async def main() -> None:
    """Runs Codex unattended on the task, then checks its work with the tests."""
    prompt = read_prompt()

    # 1. Connect to the daemon of the current user.
    # `connect` finds the socket of `sandboxd`, checks the health of the daemon and refuses an
    # API version the library was not audited on, before anything is created.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Forge the kit of the agent.
    # The daemon cannot resolve a kit by its name: a package holds what `sbx create` would send for
    # the kit. `client.package` forges the published `codex` kit through the socket alone, without
    # the `sbx` CLI: the daemon pulls the image of the kit on the first run and keeps it, the forge
    # then takes a few seconds, and the kit cache of the client keeps the package for the run.
    # `KitPackage.agent` is the agent the kit declares: its program and the options its sessions
    # start it with. Codex runs a prompt through its `exec` subcommand, which takes the options it
    # needs in place of those of the sessions of the kit,
    # `--dangerously-bypass-approvals-and-sandbox` among them: the sandbox is the boundary of what
    # the agent may do.
    package = await client.package(AGENT.value)
    kit_agent = package.agent
    if kit_agent is None:
        raise SystemExit(f"error: the {AGENT.value} kit declares no agent program")
    # `package.kit_refs` names the kits of the package, base kit first: the published one,
    # by its reference.
    print(f"the {AGENT.value} kit of {package.kit_refs[0]} is ready", file=sys.stderr)

    # 3. Write the task on the host.
    # `write_project` writes the project twice under `examples/target/automation/<run>/`:
    # `calc`, the workspace the agent changes, and `calc.orig`, a pristine copy the program
    # compares with afterwards. It returns their real paths, as a workspace must be given: it
    # is mounted at that same path inside the sandbox. The files are written off the event
    # loop, as any blocking work of an async program.
    name = fastsandbox.unique_name(f"example-{AGENT.value}-auto")
    project, original = await asyncio.to_thread(write_project, name)
    print(f"task written to {project}, mounted as the workspace", file=sys.stderr)

    # 4. Find the key of the agent in the environment.
    # `Agent.keys` names the API keys the agent takes, by the service of the kits (`openai` for
    # Codex), and the variables it reads each from, in order of preference (`OPENAI_API_KEY`,
    # then `CODEX_API_KEY`): the first one set gives the key, and keeps its name inside the
    # sandbox. The key found never enters the sandbox: the sandbox gets a placeholder in that
    # variable, and its proxy writes the key in its place, in the requests to the hosts the kit
    # declares for the service alone. `ProxiedKey.for_service` reads those hosts from the
    # package, and refuses a service no kit of the package declares: the key would have nowhere
    # to go.
    keys: list[ProxiedKey] = []
    for agent_key in AGENT.keys:
        env = next((env for env in agent_key.env if os.environ.get(env)), None)
        if env is None:
            continue
        try:
            keys.append(ProxiedKey.for_service(package, agent_key.service, env, os.environ[env]))
        except InvalidRequestError as error:
            print(f"{env} is left out: {error}", file=sys.stderr)
    if not keys:
        # The socket never reads the secrets stored with `sbx secret set`, nor tells whether
        # the daemon holds one: the credential the daemon holds for the kit applies, when it
        # authorizes it (step 6 prints those it withholds).
        names = ", ".join(env for agent_key in AGENT.keys for env in agent_key.env)
        print(
            f"no key in the environment ({names}): the agent relies on the credential the "
            "daemon holds for its kit, a subscription for instance, since nobody can log in",
            file=sys.stderr,
        )

    # 5. Describe the sandbox.
    # `KitPackage.request` is the creation request `sbx create` would send for the kit, and
    # its `with_*` methods adjust it. The project is the workspace, mounted read-write at its
    # own path: the agent changes the files of the host, as with `sbx run`, and nothing has to
    # be copied back. The copy is mounted read-only beside it, so that the agent cannot alter
    # what its work is compared with. Each proxied key puts its placeholder in its variable.
    request = (
        package.request(name)
        .with_workspace(project)
        .with_additional_workspace(Workspace(dir=original, read_only=True))
    )
    for key in keys:
        request = request.with_proxied_key(key)

    # 6. Create the sandbox, and keep it running.
    # `client.create` loads the images of the package into the daemon and creates the sandbox
    # from the request; as an `async with` block, it deletes the sandbox when the block ends,
    # on an error or Ctrl-C too. A sandbox runs only while a session is held:
    # `sandbox.running()` holds one for the block. The creation answers with the credentials
    # of the kit the daemon does not authorize (`Created.withheld`): the proxy injects nothing
    # for them, a key pushed later included.
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(kit=package, request=request)
    async with creation as sandbox, sandbox.running():
        if creation.created and creation.created.withheld:
            withheld = ", ".join(creation.created.withheld)
            print(f"the daemon withholds the credentials of the kit: {withheld}", file=sys.stderr)

        # 7. Give the keys to the proxy of the sandbox.
        # The sandbox holds the placeholders since its creation; `push_proxied_keys` gives the
        # proxy the keys that replace them, every key in one call, since a call replaces the
        # keys the sandbox had. Nothing is stored: the keys go away with the sandbox.
        if keys:
            await sandbox.push_proxied_keys(*keys)
            given = "; ".join(f"{key.env} for {', '.join(key.hosts)}" for key in keys)
            print(f"keys given to the proxy of the sandbox: {given}", file=sys.stderr)

        # 8. Run the tests before the agent.
        # `exec` runs a command to completion and returns its exit code and its output; a
        # command that fails is an outcome, not an error, unless `check=True`. The suite fails
        # here: that is the task.
        before = await sandbox.exec(["sh", "test.sh"], working_dir=project)
        print(f"tests before the agent: exit code {before.exit_code}", file=sys.stderr)

        # 9. Build the command that runs the agent unattended.
        # Neither the daemon nor the kit says how an agent runs one prompt and exits: its
        # profile does (`Agent.headless`), written from the documentation of the agent, with the
        # program its kit declares (`codex` when it names none). Codex runs one prompt with
        # `exec`, its approvals and its own sandbox off since the Docker sandbox isolates it,
        # without the check of a Git repository (`--skip-git-repo-check`, since the project is
        # none), and reports every step as a JSON event (`--json`): `headless.output` is `jsonl`.
        headless = AGENT.headless(kit_agent, prompt)
        if headless is None:
            raise SystemExit(f"error: {AGENT.value} runs no prompt without a terminal")
        print(f"running {shlex.join(headless.command)} without a terminal", file=sys.stderr)

        # 10. Run the agent, with a deadline.
        # An agent that cannot log in, or that loops, would hold the example forever: the run
        # gets `AGENT_DEADLINE`, after which the example fails, and leaving the block deletes
        # the sandbox, the agent with it. An application gets steps 2 to 10 from
        # `FastSandbox.agent`, whose task runs in a sandbox of its own with the keys of its
        # agent, and `ctx.agent.prompt(prompt)`, which runs this same command and waits for it;
        # a program, from a `SandboxSpec` launched in one call (the `blueprint` example). The
        # example spells the flow out with the client, to relay the output as it comes.
        try:
            async with asyncio.timeout(AGENT_DEADLINE):
                code = await run_agent(sandbox, headless, project)
        except TimeoutError:
            raise SystemExit(
                f"error: the agent did not finish within its deadline ({AGENT_DEADLINE:.0f} s)"
            ) from None
        print(f"agent exited with code {code}", file=sys.stderr)

        # 11. Check the work, without trusting the agent.
        # What the agent says is not the result: the tests of the project decide, run again by
        # the program. The diff against the read-only copy shows what the agent changed.
        after = await sandbox.exec(["sh", "test.sh"], working_dir=project)
        print(after.stdout, end="")
        diff = await sandbox.exec(["diff", "-ru", original, project])
        print(f"changes made by the agent:\n{diff.stdout}")

        # 12. See where the agent went on the network.
        # The proxy logs every host a sandbox reached or was refused: `client.policy.log()` is
        # the log of every sandbox, `for_sandbox` keeps the traffic of this one. The network
        # is not narrowed to the hosts of the agent, since a rule of a sandbox cannot override
        # the global `default-allow-all` rule: the example reports what the agent reached.
        log = (await client.policy.log()).for_sandbox(sandbox.name)
        for host in log.allowed_hosts:
            print(f"network: reached {host.host} ({host.count_since} times)", file=sys.stderr)
        for host in log.blocked_hosts:
            print(f"network: refused {host.host} ({host.count_since} times)", file=sys.stderr)

    # 13. The verdict: the tests, not the agent.
    # Leaving the block deleted the sandbox, the keys with it, as it does on an error or Ctrl-C;
    # the project stays on the host, as the agent left it. The verdict comes after the deletion,
    # as nothing of the sandbox is needed for it.
    print(f"sandbox {name} deleted; the project stays in {project}", file=sys.stderr)
    if not after.ok:
        raise SystemExit("error: the tests still fail after the agent")
    print("the tests pass after the agent", file=sys.stderr)


async def run_agent(sandbox: Sandbox, headless: Headless, project: str) -> int:
    """Runs the command of `headless` in `project`, without a terminal, and returns its exit code.

    The output is relayed as it comes: text as it is, JSON events summarized one per line, the
    standard error of the agent to the standard error.
    """
    # `attach` starts the command and gives its output chunk by chunk, as it comes, where
    # `exec` would give it all at the end. Without a terminal (`tty` is off by default), the
    # standard output and the standard error come in chunks of their own.
    session = await sandbox.attach(headless.command, working_dir=project)
    # Nothing is typed: closing the input keeps the agent from waiting for it.
    await session.close_stdin()
    pending = b""
    async for chunk in session:
        if chunk.stream != "stdout":
            write_now(sys.stderr.buffer, chunk.data)
        elif headless.output == "text":
            write_now(sys.stdout.buffer, chunk.data)
        else:
            # A chunk holds any part of the output: an event may span chunks, so the output
            # is cut at its newlines, and the last line, incomplete, waits for the next chunk.
            pending += chunk.data
            *lines, pending = pending.split(b"\n")
            for line in lines:
                if (summary := summarize(line)) is not None:
                    write_now(sys.stdout.buffer, summary.encode())
    if (summary := summarize(pending)) is not None:
        write_now(sys.stdout.buffer, summary.encode())
    # The output ends when the agent closes it; its exit code follows, awaited for at most
    # `EXIT_TIMEOUT` seconds.
    return await session.wait(EXIT_TIMEOUT)


def read_prompt() -> str:
    """The prompt given on the command line, or the default task; `--help` prints the docstring."""
    parser = argparse.ArgumentParser(
        prog=f"just example agent-{AGENT.value}-automation",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "prompt",
        nargs=argparse.REMAINDER,
        metavar="PROMPT",
        help="the task for the agent, replacing the default one",
    )
    words: list[str] = parser.parse_args().prompt
    return " ".join(words) or DEFAULT_PROMPT


def write_now(stream: BinaryIO, data: bytes) -> None:
    """Writes `data` to `stream` at once, after what `print` has buffered."""
    sys.stdout.flush()
    sys.stderr.flush()
    stream.write(data)
    stream.flush()


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
