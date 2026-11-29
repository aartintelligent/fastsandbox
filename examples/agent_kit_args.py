"""Kit arguments chosen when the `sbx` CLI compiles a kit: the model and the effort of `claude`.

A kit declares its arguments with a default, a description and a pattern or a
list of values; the `claude` kit declares `model` and `reasoningEffort`. The
`sbx` CLI resolves their values into the kit artifact when it compiles the
kit, as `sbx create --kit-arg model=…` does: the sandbox gets them as
environment variables, and the install command of the kit writes them into
`~/.claude/settings.json`. A program that offers a choice of model compiles
one package per choice, once, and creates its sandboxes from it. The
`agent-kit-forge` example chooses the same arguments without the CLI, with a
package forged through the socket alone.

What the example does:

1. It connects to the daemon.
2. It composes the `claude` kit with `model=claude-haiku-5-5` and
   `reasoningEffort=low`.
3. It takes the package of that composition from a kit cache that compiles
   with the `sbx` CLI: compiled the first time, then kept on disk for the next
   runs while it suits the daemon.
4. It creates a sandbox from that package, and keeps it running.
5. It reads both values in the environment of the sandbox.
6. It reads them in the settings of Claude Code.

Claude Code is never started: no credential is used. The example needs the
daemon running for the current user and the `sbx` CLI on `PATH`, run as the
user who owns the daemon. The first run compiles the kit: the CLI creates a
throw-away sandbox once, and can take a few minutes while it pulls the images
of the kit. The sandbox is deleted when the example ends, on an error or
Ctrl-C too; the package stays under `examples/target/kits/` for the next runs,
and is compiled again when the daemon runs another `sbx` version.

Run it with:

    just example agent-kit-args
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import fastsandbox
from fastsandbox import Agent, Kit, KitCache

KITS = Path(__file__).resolve().parent / "target" / "kits"
"""Where the kits compiled by the examples are kept.

A later run takes its kit from there, as long as it was compiled by the `sbx`
version the daemon runs.
"""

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
    # its arguments as `sbx create --kit-arg` takes them: `name=value` for every kit of the
    # composition. The arguments are part of the composition: its label,
    # `claude@model=…,reasoningEffort=…`, names it in the messages, and the kit cache keeps a
    # package for each composition, apart from the plain `claude` kit.
    kit = Kit(base=Agent.CLAUDE.value, args={"model": MODEL, "reasoningEffort": EFFORT})

    # 3. Take the package from a kit cache that compiles with the `sbx` CLI.
    # Given `sbx`, the cache compiles a composition it does not hold: the compiler runs
    # `sbx create` once, found on `PATH`, on a throw-away sandbox it removes, behind a proxy
    # that keeps the exact bytes the CLI sends, so that the package replays them through the
    # socket alone. Its work directory, which holds the socket of that proxy, is a temporary
    # one, removed after the compilation. The CLI checks every value against the values or
    # the pattern the kit declares: an argument the kit does not declare, or a value it refuses,
    # fails the compilation (`KitCompileError`) before any sandbox is created from it.
    # Given a directory, the cache keeps the package there, by composition: a later run with
    # the same arguments takes it from there, as long as the daemon runs the `sbx` version
    # that compiled it (`KitPackage.suits`); another choice of model is another composition,
    # compiled once too.
    cache = KitCache(KITS, sbx="sbx")
    print(
        f"the {kit.label} kit, compiled with the sbx CLI or taken from the cache (a first "
        "compilation can take a while)",
        file=sys.stderr,
    )
    package = await cache.package(client, kit)
    print(f"{kit.label}: compiled by sbx {package.compiled_with or '?'}, kept for the next runs")

    # 4. Create the sandbox, and keep it running.
    # `client.create` loads the images of the package into the daemon and creates the sandbox
    # with the request the CLI sent, the arguments resolved in it; as an `async with` block, it
    # deletes the sandbox when the block ends, on an error or Ctrl-C too. A sandbox runs only
    # while a session is held: `sandbox.running()` holds one for the block. Claude Code is
    # never started, so no credential is sent; the answer of the creation still names the
    # credentials its kit declares that the daemon withholds, which the proxy would not add to
    # the requests of the agent.
    name = fastsandbox.unique_name("example-kit-args")
    creation = client.create(name, kit=package)
    async with creation as sandbox, sandbox.running():
        print(f"sandbox {sandbox.name} created and running", file=sys.stderr)
        if creation.created and creation.created.withheld:
            print(f"the daemon withholds {', '.join(creation.created.withheld)} from it")

        # 5. Read the arguments from the environment of the sandbox.
        # The kit sets each argument in a variable of the sandbox: `CLAUDE_MODEL` and
        # `CLAUDE_REASONING_EFFORT`. `printenv` prints their values, one per line, in the order
        # asked, and fails when a variable is not set: `check=True` turns that into a
        # `CommandFailedError`.
        output = await sandbox.exec(
            ["printenv", "CLAUDE_MODEL", "CLAUDE_REASONING_EFFORT"], check=True
        )
        env = output.stdout.splitlines()
        if env != [MODEL, EFFORT]:
            raise SystemExit(f"error: unexpected environment: {env}")
        print(f"environment of the sandbox: CLAUDE_MODEL={MODEL}, CLAUDE_REASONING_EFFORT={EFFORT}")

        # 6. Read them from the settings of Claude Code.
        # The install command of the kit, run at creation, writes the arguments into
        # `~/.claude/settings.json`, which Claude Code reads when it starts. `read_file` gives
        # the file as bytes, through the socket, as a tar archive the daemon makes of it: no
        # command runs in the sandbox. Only the two fields written from the arguments are read.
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
