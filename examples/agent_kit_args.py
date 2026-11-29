"""Arguments a kit declares, chosen when it is forged: the model and the effort of `claude`.

A kit declares its arguments with a default, a description and a pattern or a
list of values; the `claude` kit declares `model` and `reasoningEffort`. The
forge checks their values as the `sbx` CLI does and resolves them into the kit
artifact, as `sbx create --kit-arg model=…` does (`Kit(args=…)`): the sandbox
gets them as environment variables, and the install command of the kit writes
them into `~/.claude/settings.json`. A value the kit refuses is an
`InvalidKitError` before anything is created. A program that offers a choice
of model makes one package per choice and creates its sandboxes from it; the
kit cache keeps each composition apart.

The example creates the sandbox and reads both, without starting Claude Code:
no credential is used. It needs no `sbx` CLI, and leaves nothing behind: the
sandbox is removed when it ends.

Run it with:

    just example agent-kit-args
"""

from __future__ import annotations

import json
import sys

import fastsandbox
from fastsandbox import Agent, Kit

MODEL = "claude-haiku-5-5"
"""The model chosen for the sandbox."""

EFFORT = "low"
"""The effort chosen for the sandbox."""

SETTINGS = "/home/agent/.claude/settings.json"
"""The settings of Claude Code in the sandbox, written by the install command of the kit."""


async def main() -> None:
    """Creates a sandbox of the `claude` kit with a model and an effort, and reads both back."""
    # 1. Connect to the daemon of the current user.
    # `connect` finds the socket of `sandboxd`, checks the health of the daemon and refuses an
    # API version the library was not audited on, before anything is created.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Compose the kit, with its arguments.
    # A `Kit` names a base kit as `sbx create` takes it, here the published `claude` kit, and
    # its arguments as `sbx create --kit-arg` takes them. The arguments are part of the
    # composition: its label tells it apart from the plain `claude` kit, and the kit cache keeps
    # a package for each.
    kit = Kit(base=Agent.CLAUDE.value, args={"model": MODEL, "reasoningEffort": EFFORT})

    # 3. Forge the package.
    # `client.package` forges the kit through the socket alone, without the `sbx` CLI: the
    # daemon pulls the image of the kit on the first run and keeps it, and the forge reads the
    # descriptor of the kit from it, then takes a few seconds. The forge checks each value
    # against the values or the pattern the kit declares, as the CLI does: a value the kit
    # refuses, or an argument it does not declare, is an `InvalidKitError` here, before
    # anything is created. The values are then substituted in the commands of the kit and set
    # in its variables.
    print(f"forging the {kit.label} kit without the sbx CLI", file=sys.stderr)
    package = await client.package(kit)

    # 4. Create the sandbox, and keep it running.
    # `client.create` loads the images of the package into the daemon and creates the sandbox;
    # as an `async with` block, it deletes the sandbox when the block ends, on an error or
    # Ctrl-C too. A sandbox runs only while a session is held: `sandbox.running()` holds one
    # for the block. Claude Code is never started, so no credential is sent; the answer of the
    # creation still names the credentials its kit declares that the daemon withholds, which
    # the proxy would not add to the requests of the agent.
    name = fastsandbox.unique_name("example-kit-args")
    creation = client.create(name, kit=package)
    async with creation as sandbox, sandbox.running():
        print(f"sandbox {sandbox.name} created and running", file=sys.stderr)
        if creation.created and creation.created.withheld:
            print(f"the daemon withholds {', '.join(creation.created.withheld)} from it")

        # 5. Read the arguments from the environment of the sandbox.
        # The kit sets each argument in a variable of the sandbox: `CLAUDE_MODEL` and
        # `CLAUDE_REASONING_EFFORT`. `check=True` turns a failed command into a
        # `CommandFailedError`: `printenv` fails when a variable is not set.
        output = await sandbox.exec(
            ["printenv", "CLAUDE_MODEL", "CLAUDE_REASONING_EFFORT"], check=True
        )
        env = output.stdout.splitlines()
        if env != [MODEL, EFFORT]:
            raise SystemExit(f"error: unexpected environment: {env}")
        print(f"environment of the sandbox: CLAUDE_MODEL={MODEL}, CLAUDE_REASONING_EFFORT={EFFORT}")

        # 6. Read them from the settings of Claude Code.
        # The install command of the kit, run at creation, writes the arguments into
        # `~/.claude/settings.json`, which Claude Code reads when it starts: `read_file` gives
        # the file as bytes. Only the two fields written from the arguments are read.
        settings = json.loads(await sandbox.read_file(SETTINGS))
        if settings.get("model") != MODEL or settings.get("effortLevel") != EFFORT:
            raise SystemExit(
                f"error: unexpected settings: model {settings.get('model')!r}, "
                f"effortLevel {settings.get('effortLevel')!r}"
            )
        print(f"~/.claude/settings.json: model {MODEL}, effortLevel {EFFORT}")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` block above removes the sandbox on the way out.
    fastsandbox.run(main())
