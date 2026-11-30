"""Kiro reviews code for a Python program, without a terminal: findings it can act on.

The example copies a small project into a throw-away sandbox, a calculator in
POSIX shell whose `sub` operation adds, and runs Kiro on one prompt in
its non-interactive mode, as `kiro chat --no-interactive` does: review `calc.sh`, and write the
findings to `review.json`. No terminal opens. The program reads that file back
as Python data, prints each finding, and checks that the bug was found. The
sandbox is deleted at the end.

This is the review step of a pipeline: a pull request, a nightly job or a
commit hook hands code to an agent, and the program decides on what comes back,
a list it can post, count or gate on, rather than prose for a person to read.
The agent works on a copy, in a sandbox of its own: whatever it runs there, the
host is untouched. `agent-kiro-mcp` has the agent use a tool of the host, an
issue tracker; `agent-kiro-automation` has it fix the bug, checked by the
tests.

The command comes from the profile of the agent (`Agent.headless`), with the
program and the run options its kit declares:

    kiro chat --trust-all-tools --no-interactive <prompt>

Credentials, required since nobody can log in: `KIRO_API_KEY` (paid plans),
given to the agent process as is: `sbx` knows no service secret for Kiro, so
the key is visible inside the sandbox.

It needs no `sbx` CLI: the kit is forged through the socket.

Run it with:

    just example agent-kiro
"""

from __future__ import annotations

import json
import os
import shlex
import sys

import fastsandbox
from common import project
from common.summary import summarize
from fastsandbox import Agent, AgentRunner

AGENT = Agent.KIRO
"""The agent of the example: Kiro, run by the published kit `kiro`."""

WORKDIR = "/tmp/calc"
"""Where the project is copied in the sandbox, and where the agent works."""

PROMPT = (
    "Review calc.sh for bugs. Write your findings to review.json as a JSON array of objects "
    'with two keys: "line", the line number, and "problem", one sentence. Write nothing else '
    "to that file, and change no other file."
)
"""The task of the agent: a review whose findings come back as data."""

BUG_LINE = 8
"""The line of `calc.sh` whose `sub` adds: the finding the review must hold."""

AGENT_DEADLINE = 300.0
"""How long the agent may take, in seconds."""


async def main() -> None:
    """Has Kiro review the task project in a sandbox, and reads its findings back."""
    # 1. Connect to the daemon of the current user.
    # `connect` finds the socket of `sandboxd` and checks the API version it speaks: a daemon
    # the library was not audited on is refused here, before anything is created.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Get the kit of the agent, `kiro`, published as `docker.io/sbx/kiro:latest`.
    # The kit cache of the client forges its package without the `sbx` CLI on first use: the
    # daemon pulls the image of the kit once, then forging takes a few seconds. The package holds
    # the kit as the CLI resolves it, so the daemon treats the credential the kit declares as it
    # does for a sandbox `sbx create` makes. `KitPackage.agent` is the agent the kit declares: its
    # program and the options it runs with.
    package = await client.package(AGENT.value)
    kit_agent = package.agent
    if kit_agent is None:
        raise SystemExit(f"error: the {AGENT.value} kit declares no agent program")
    print(f"the {AGENT.value} kit of {package.kit_refs[0]} is ready", file=sys.stderr)

    # 3. Check that the key of the agent is in the environment.
    # Kiro reads its key in clear: `sbx` knows no service for it, so no proxy can hold it in its
    # place. `AgentRunner` gives the agent the variables of `Agent.KIRO.forwarded_env` found in
    # the environment of this program, `KIRO_API_KEY`, for its run alone: the key is visible
    # inside the sandbox while the agent runs.
    if not any(os.environ.get(env) for env in AGENT.forwarded_env):
        raise SystemExit(f"error: Kiro needs its key in {', '.join(AGENT.forwarded_env)}")

    # 4. Write the creation request of the sandbox.
    # The package gives the request of its kit. Nothing of the host is mounted: the project is
    # copied in, and the review comes back as a file.
    name = fastsandbox.unique_name(f"example-{AGENT.value}")
    request = package.request(name)

    # 5. Create the sandbox, and keep it running while the agent works.
    # Used as `async with`, the creation deletes the sandbox on the way out, whatever happens,
    # Ctrl-C included. The daemon stops a sandbox about 30 seconds after its last session
    # closes: `running()` holds one for the block.
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(kit=package, request=request)
    async with creation as sandbox, sandbox.running():
        # 6. Say which credentials the daemon withholds, and say how the key reaches the agent.
        # The daemon gives the sandbox the credential it holds for a service of the kit only
        # when it authorizes it: `created.withheld` names those it does not.
        if creation.created and creation.created.withheld:
            withheld = ", ".join(creation.created.withheld)
            print(f"the daemon withholds the credentials of the kit: {withheld}", file=sys.stderr)
        print("KIRO_API_KEY goes to the agent with its run, in clear", file=sys.stderr)

        # 7. Copy the project into the sandbox.
        # The directory is made by the user of the kit, who runs the agent, so that the agent
        # can write its review there; `write_file` then copies each file of the project.
        await sandbox.exec(["mkdir", "-p", WORKDIR], check=True)
        for file_name, text in project.task_files().items():
            await sandbox.write_file(f"{WORKDIR}/{file_name}", text)
        print(f"project copied to {WORKDIR}", file=sys.stderr)

        # 8. Run the agent on the review, without a terminal, and wait for it.
        # `AgentRunner` runs an agent in a sandbox: `command` is the command of its profile
        # (`Agent.headless`) with the program and the run options of its kit, and `prompt` runs
        # it in `working_dir` with no terminal, its input closed, and returns its exit code and
        # its output once it exits. The deadline bounds the wait: an agent that cannot log in, or
        # that loops, makes the example fail, and leaving the block removes the sandbox. An
        # application of tasks gets the same runner as `ctx.agent`.
        runner = AgentRunner(sandbox, AGENT, kit_agent)
        print(f"running {shlex.join(runner.command(PROMPT))}", file=sys.stderr)
        run = await runner.prompt(PROMPT, working_dir=WORKDIR, timeout=AGENT_DEADLINE)
        for line in run.stdout.splitlines():
            if (summary := summarize(line.encode())) is not None:
                print(summary, end="", file=sys.stderr, flush=True)
        if not run.ok:
            raise SystemExit(f"error: the agent exited with code {run.exit_code}")

        # 9. Read the review back, as data.
        # The findings are a file the agent wrote, not its prose: the program reads it from the
        # sandbox before the sandbox goes, and parses it.
        text = await sandbox.read_text(f"{WORKDIR}/review.json")
    print(f"sandbox {name} deleted", file=sys.stderr)

    # 10. Act on the findings: print them, and check that the bug is among them.
    # The program decides, not the agent: the review fails when it is no list of findings, or
    # when none points at the `sub` of line 8.
    findings = json.loads(text)
    if not isinstance(findings, list):
        raise SystemExit("error: review.json holds no list of findings")
    for finding in findings:
        print(f"calc.sh:{finding.get('line')}: {finding.get('problem')}")
    if not any(
        finding.get("line") == BUG_LINE or "sub" in str(finding.get("problem", "")).lower()
        for finding in findings
    ):
        raise SystemExit(f"error: the review misses the bug of line {BUG_LINE}")
    print(f"the review found the bug of line {BUG_LINE}", file=sys.stderr)


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` block above deletes the sandbox on the way out.
    fastsandbox.run(main())
