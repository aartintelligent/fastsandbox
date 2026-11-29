"""A mixin kit added to running shell sandboxes: installed in place, or by a container swap.

A sandbox need not be created with every kit it will need: a program that gives
a running sandbox more tools on demand (a language toolchain, the client of a
database, the tools of a project) adds a mixin to it, without creating it again
and losing the work done in it. The mixin of the examples
(`examples/kits/example-mixin/spec.yaml`) writes a marker file when it is
installed. Each sandbox is created from the `shell` kit alone, given some work
in progress, then gets the mixin from a package of both kits:

- **in place** (`KitPackage.install_into`): the install command runs in the
  running container. Fast, but the kit list of the sandbox stays as it was,
  so a recreation of the container would lose the kit;
- **by a swap** (`KitPackage.add_to`): the daemon commits the container to an
  image, then recreates it with the longer kit list. The work in progress is
  kept, the sandbox keeps its identity, and the kit list now holds the mixin.

A third sandbox gets both changes by hand, from the parts of the package (its
kit artifacts and references, the agent its base kit describes, its images)
and the two routes of the daemon (`Sandbox.add_kit_artifact`,
`Sandbox.swap_container`): what a program does to compose kits itself.

Why the `sbx` CLI compiles the mixin: it is given by reference, as
`sbx create --kit ./example-mixin` takes it, a kit directory whose `spec.yaml`
is written in YAML. The forge of the library (`KitForge`, `Mixin.read`) reads a
`spec.yaml` written in the JSON subset of YAML only, and leaves a kit of an
image, a ZIP file or a Git repository to the CLI. So the package of the `shell`
kit and this mixin comes from a kit cache given the CLI (`KitCache(sbx="sbx")`):
it runs `sbx create` once on a throw-away sandbox, behind a proxy that keeps
what the CLI sends, and keeps the package while the daemon runs the same `sbx`
version. The plain `shell` kit the sandboxes start from is forged without the
CLI, as in the other examples; `shell-forge` forges mixins written in Python or
read from a JSON `spec.yaml`, without the CLI.

It needs the daemon running for the current user and the `sbx` CLI on `PATH`.
The first run compiles the package with the CLI, which can take a few minutes;
it is kept under `examples/target/kits/` for the next runs, and compiled again
when the daemon runs another `sbx` version or the `spec.yaml` of the mixin
changes. Each sandbox is deleted at the end of its step; the kit images stay on
the daemon, as the cache of the next sandboxes.

Run it with:

    just example shell-kits
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox import Kit, KitAgent, KitCache
from fastsandbox.models import SwapRequest

if TYPE_CHECKING:
    from fastsandbox import Client, KitPackage, Sandbox

EXAMPLES = Path(__file__).resolve().parent
"""The directory of the examples."""

COMPILED = EXAMPLES / "target" / "kits"
"""Where the kits the `sbx` CLI compiles for the example are kept, for the next runs."""

MIXIN = EXAMPLES / "kits" / "example-mixin"
"""The mixin kit of the examples, by its canonical path."""

MARKER = "/home/agent/example-mixin.txt"
"""The file the mixin writes when it is installed."""

WORK = "/home/agent/work-in-progress.txt"
"""Work in progress, written before the kit changes."""

KITS_LABEL = "com.docker.sandbox.kits"
"""Label of a sandbox that lists its kits, as a JSON array of references."""


@dataclass(frozen=True)
class State:
    """What the example compares before and after a kit change.

    Attributes:
        id: Identifier of the sandbox.
        kits: Number of kits the sandbox lists.
        marker: Whether the marker of the mixin is there.
    """

    id: str
    kits: int
    marker: bool


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, checks the health and the API version
    # of the daemon, and raises `DaemonUnavailableError` when it is not running. One client
    # serves the whole program: it opens a connection per request.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Take the package of the `shell` kit the sandboxes start from.
    # The daemon cannot resolve a kit by its name: it creates a sandbox from a kit package.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    base = await client.package("shell")

    # 3. Take the package of the `shell` kit and the mixin, compiled by the `sbx` CLI.
    # The composition is the one `sbx create shell --kit <mixin>` takes; the mixin is named
    # by its canonical path, which keeps the composition the same wherever the example is
    # run from. A kit cache given the CLI and a directory compiles it there, in a directory
    # named after the composition: it runs the `sbx` of `PATH` once, on a throw-away
    # sandbox it removes, pointed at a capturing proxy, and the kit images the CLI builds
    # stay on the daemon. It compiles again when the daemon runs another `sbx` version
    # (`KitPackage.suits`), or when the text of the `spec.yaml` of the mixin changed.
    cache = KitCache(COMPILED, sbx="sbx")
    mixed_kit = Kit(base="shell", mixins=(str(MIXIN),))
    print(
        f"the {mixed_kit.label} kit, compiled with the sbx CLI or taken from the cache "
        "(a first compilation can take a while)",
        file=sys.stderr,
    )
    mixed = await cache.package(client, mixed_kit)
    print(
        f"the {mixed_kit.label} package, compiled by sbx {mixed.compiled_with or '?'}, "
        f"suits the daemon: {mixed.suits(client)}"
    )

    # 4. Install the mixin in place, in a running sandbox of the base kit.
    # Fast, but the kit list of the sandbox stays as it was: a container created again would
    # lose the mixin.
    await in_place(client, base, mixed)

    # 5. Add the mixin by a swap of the container.
    # The daemon commits the container to an image and creates it again with the longer kit
    # list: the work in progress is kept, and the kit list holds the mixin.
    await by_swap(client, base, mixed)

    # 6. Make both changes by hand, from the parts of the package.
    # What a program that composes kits itself does: the kit artifacts and references of the
    # package, its images, and the two routes of the daemon.
    await by_hand(client, base, mixed)


async def in_place(client: Client, base: KitPackage, mixed: KitPackage) -> None:
    """Installs the mixin of `mixed` in place, in a running sandbox of `base`.

    The sandbox has a name unique to this run, so that two runs never meet; the `async
    with` block deletes it at the end of the step, also when the step fails or Ctrl-C is
    pressed. `install_into` loads the images of the mixin, then runs its install commands in
    the running container, and returns how many mixins it installed; the base kit of the
    package is skipped, the sandbox has one. The kit list of the sandbox stays as it was: a
    container created again would lose the mixin.

    Raises:
        SystemExit: When the mixin did not run, or the kit list changed.
    """
    name = fastsandbox.unique_name("example-kits-in-place")
    creation = client.create(name, kit=base)
    async with creation as sandbox, sandbox.running():
        # The daemon withholds the credentials a kit declares and no bindings file
        # authorizes; the shell kit declares none.
        if creation.created and creation.created.withheld:
            print(f"the daemon withholds: {', '.join(creation.created.withheld)}")
        before = await prepare(sandbox)
        installed = await mixed.install_into(sandbox)
        after = await state(sandbox)
        print(
            f"in place: {installed} mixin installed, marker {presence(after.marker)}, "
            f"same sandbox: {after.id == before.id}, "
            f"kits listed: {before.kits} then {after.kits}"
        )
        if not after.marker:
            raise SystemExit("error: the mixin did not run")
        if after.kits != before.kits:
            raise SystemExit("error: the kit list changed")


async def by_swap(client: Client, base: KitPackage, mixed: KitPackage) -> None:
    """Adds the mixin of `mixed` to a sandbox of `base` by a swap of its container.

    `add_to` loads the images of the package, then asks the daemon to commit the container
    to an image and create it again with the kit list of the package: the work in progress
    is kept, and the sandbox keeps its identity. Nothing asks for an approval: the network
    rules of the mixin, were there any, would apply at once. The new container needs a
    session of its own, hence a second `sandbox.running()` block.

    Raises:
        SystemExit: When the mixin did not run, the work was lost, or the kit list did not
            grow.
    """
    name = fastsandbox.unique_name("example-kits-swap")
    creation = client.create(name, kit=base)
    async with creation as sandbox:
        # As in the first step: none for the shell kit.
        if creation.created and creation.created.withheld:
            print(f"the daemon withholds: {', '.join(creation.created.withheld)}")
        async with sandbox.running():
            before = await prepare(sandbox)
            outcome = await mixed.add_to(sandbox)
            print(
                "container swapped: the previous one committed to "
                f"{outcome.committed_image_id or 'an image'}"
            )
        async with sandbox.running():
            after = await state(sandbox)
            work = (await sandbox.exec(["cat", WORK])).ok
            print(
                f"by a swap: marker {presence(after.marker)}, "
                f"work in progress {'kept' if work else 'lost'}, "
                f"same sandbox: {after.id == before.id}, "
                f"kits listed: {before.kits} then {after.kits}"
            )
            if not after.marker:
                raise SystemExit("error: the mixin did not run")
            if not work:
                raise SystemExit("error: the work in progress was lost")
            if after.kits != before.kits + 1:
                raise SystemExit("error: the kit list did not grow")


async def by_hand(client: Client, base: KitPackage, mixed: KitPackage) -> None:
    """Makes the same two changes by hand, from the parts of the package.

    Its kit artifacts and references, base kit first, its images, then the two routes of
    the daemon: an artifact installed in place, and a swap with the complete kit list. The
    daemon resolves nothing itself: the images of the mixin are loaded first.

    Raises:
        SystemExit: When the base kit describes no agent, the mixin did not run, or the kit
            list did not grow.
    """
    # A package lists its kits base first: the artifact of the base kit describes the agent
    # of the sandbox, the next ones are the mixins.
    artifacts = mixed.kit_artifacts
    refs = mixed.kit_refs
    agent = KitAgent.from_artifact(artifacts[0])
    if agent is None:
        raise SystemExit("error: the base kit has no manifest")
    print(
        f"the package holds {len(refs)} kits, base first: "
        f"agent {agent.name} ({agent.binary or 'no program'}), then {', '.join(refs[1:])}"
    )
    name = fastsandbox.unique_name("example-kits-by-hand")
    creation = client.create(name, kit=base)
    async with creation as sandbox:
        # As in the first step: none for the shell kit.
        if creation.created and creation.created.withheld:
            print(f"the daemon withholds: {', '.join(creation.created.withheld)}")
        async with sandbox.running():
            before = await prepare(sandbox)
            # The images of the mixin first: the daemon resolves nothing itself. In place,
            # the artifact of the mixin alone.
            await mixed.load_images(sandbox.client)
            await sandbox.add_kit_artifact(artifacts[1])
            if not (await state(sandbox)).marker:
                raise SystemExit("error: the mixin did not run")
            print("by hand, in place: the artifact of the mixin installed")

            # By a swap: the whole kit list, base kit included, under a container name of
            # its own, which the daemon gives the new container.
            request = SwapRequest(
                docker_name_override=f"{sandbox.name}-swap-by-hand",
                kit_artifacts=artifacts,
                kit_refs=refs,
            )
            await sandbox.swap_container(request)
        async with sandbox.running():
            after = await state(sandbox)
            if after.kits != before.kits + 1:
                raise SystemExit("error: the kit list did not grow")
            print(f"by hand, by a swap: the complete kit list, {after.kits} kits listed")


async def prepare(sandbox: Sandbox) -> State:
    """Writes the work in progress, and checks that the mixin is not there yet.

    Returns the state of the sandbox before the kit change.

    Raises:
        SystemExit: When the marker of the mixin is already there.
    """
    await sandbox.write_file(WORK, "half done\n")
    current = await state(sandbox)
    if current.marker:
        raise SystemExit("error: the mixin is there too early")
    return current


async def state(sandbox: Sandbox) -> State:
    """The identifier, kit count and marker of `sandbox`.

    The daemon lists the kits of a sandbox in a label of its container, a JSON array: an
    install in place leaves it, a swap writes it again.

    Raises:
        SystemExit: When the sandbox lists no kits.
    """
    info = await sandbox.inspect()
    listed = info.labels.get(KITS_LABEL)
    if listed is None:
        raise SystemExit("error: the sandbox lists no kits")
    try:
        kits = json.loads(listed)
    except ValueError:
        raise SystemExit("error: the kit list is not a JSON array") from None
    marker = (await sandbox.exec(["test", "-e", MARKER])).ok
    return State(id=info.id, kits=len(kits), marker=marker)


def presence(present: bool) -> str:
    """`there` or `absent`."""
    return "there" if present else "absent"


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
