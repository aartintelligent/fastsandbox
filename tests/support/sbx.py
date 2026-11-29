"""Plays the `sbx` CLI for the kit compiler, so that a compilation runs without Docker Sandboxes.

The compiler runs `sbx --no-input create --name <sandbox> --no-progress [--kit <kit>]...
[--kit-arg <name>=<value>]... <base>` with `DOCKER_SANDBOXES_API` naming its capturing proxy, and
writes the package from what the CLI sends through it. This program sends what the CLI would: the
creation of the sandbox, its base kit and its mixins named in the request, as a fake package
names them. It appends each run to the JSON lines file `$FAKE_SBX_LOG`: the base kit, the mixins,
the kit arguments, and the `spec.yaml` of each mixin given as a directory, as the CLI reads it. A
base kit named `fail` fails the run, as the CLI does when it cannot build a kit.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import sys
from pathlib import Path

import fastsandbox
from fastsandbox.models import CreateRequest


def options(args: list[str], name: str) -> list[str]:
    """The values of the option `name` in `args`, in order."""
    return [value for option, value in itertools.pairwise(args) if option == name]


def step(what: str) -> None:
    """Says on standard error how far the run went, as the compiler keeps its last lines."""
    print(f"fake sbx: {what}", file=sys.stderr, flush=True)


def record(args: list[str]) -> None:
    """Appends what the run of `args` was given to `$FAKE_SBX_LOG`."""
    mixins = options(args, "--kit")
    run = {
        "base": args[-1],
        "mixins": mixins,
        "args": dict(arg.split("=", 1) for arg in options(args, "--kit-arg")),
        "specs": {
            mixin: (Path(mixin) / "spec.yaml").read_text()
            for mixin in mixins
            if (Path(mixin) / "spec.yaml").is_file()
        },
    }
    with Path(os.environ["FAKE_SBX_LOG"]).open("a") as log:
        log.write(json.dumps(run) + "\n")


async def create(args: list[str]) -> None:
    """Creates the sandbox the CLI would for `args`, through the socket it is pointed at."""
    base, mixins = args[-1], options(args, "--kit")
    # A base kit named without a slash is an agent; any other is built on the shell.
    agent = base if "/" not in base else "shell"
    client = await fastsandbox.connect()
    step("connected through the proxy of the compiler")
    request = CreateRequest(
        name=options(args, "--name")[0],
        agent=agent,
        kits=[f"docker.io/sbx/{agent}:latest", *mixins],
        kit_artifacts=[{} for _ in range(1 + len(mixins))],
    )
    await client.sandboxes.create(request)
    step("created the sandbox")


def main(args: list[str]) -> int:
    """Runs `sbx` with `args`; returns its exit status."""
    record(args)
    step("recorded the run")
    if args[-1] == "fail":
        print("ERROR: the kit cannot be built", file=sys.stderr)
        return 1
    asyncio.run(create(args))
    step("done")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
