"""A mixin kit added to running shell sandboxes: installed in place, or by a container swap.

A sandbox need not be created with every kit it will need: a program can add a
mixin to a sandbox that runs, with its work in progress. The mixin of the
examples (`examples/kits/example-mixin/spec.yaml`) writes a marker file when
it is installed. Its `spec.yaml` is written in YAML, which only the `sbx` CLI
reads: the example takes its package from a kit cache given the CLI
(`KitCache(sbx="sbx")`), which compiles it once with the `shell` base kit, as
a package of both. Each sandbox is created from the `shell` kit alone, given
some work in progress, then gets the mixin from that package:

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

It needs the daemon running for the current user and the `sbx` CLI on `PATH`.
The first run compiles both packages with the CLI, which runs `sbx create`
once on a throw-away sandbox each and can take a few minutes; they are kept in
`~/.cache/fastsandbox/kits`, or `$FASTSANDBOX_KIT_CACHE`, for the next runs,
and compiled again when the daemon runs another `sbx` version. The sandboxes
are deleted at the end; the kit images stay on the daemon, as the cache of the
next sandboxes.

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

MIXIN = Path(__file__).resolve().parent / "kits" / "example-mixin"
"""The mixin kit of the examples."""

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

    # 2. Take the packages of the `shell` kit, alone and with the mixin, from the CLI.
    # The forge of the library reads a `spec.yaml` written in the JSON subset of YAML only;
    # this mixin is written in YAML, so the example asks a kit cache given the `sbx` CLI.
    # The CLI runs `sbx create` once, on a throw-away sandbox, behind a proxy that captures
    # what it sends: a few minutes for the first run, nothing for the next ones while the
    # daemon runs the same `sbx` version (`KitPackage.suits`). A composition names its
    # mixins as `sbx create --kit` does, here by absolute path.
    cache = KitCache(sbx="sbx")
    mixed_kit = Kit(base="shell", mixins=(str(MIXIN),))
    print(
        f"compiling the shell and {mixed_kit.label} kits with the sbx CLI, unless the cache"
        " holds them (the first run can take a while)",
        file=sys.stderr,
    )
    base = await cache.package(client, "shell")
    mixed = await cache.package(client, mixed_kit)
    print(
        f"packages compiled by sbx {base.compiled_with or '?'}, "
        f"suit the daemon: {base.suits(client) and mixed.suits(client)}"
    )

    # 3. Install the mixin in place, in a running sandbox of the base kit.
    # Fast, but the kit list of the sandbox stays as it was: a container created again would
    # lose the mixin.
    await in_place(client, base, mixed)

    # 4. Add the mixin by a swap of the container.
    # The daemon commits the container to an image and creates it again with the longer kit
    # list: the work in progress is kept, and the kit list holds the mixin.
    await by_swap(client, base, mixed)

    # 5. Make both changes by hand, from the parts of the package.
    # What a program that composes kits itself does: the kit artifacts and references of the
    # package, its images, and the two routes of the daemon.
    await by_hand(client, base, mixed)


async def in_place(client: Client, base: KitPackage, mixed: KitPackage) -> None:
    """Installs the mixin of `mixed` in place, in a running sandbox of `base`.

    `install_into` runs the install of the kits the sandbox lacks in its running container,
    and returns how many it installed. The kit list of the sandbox stays as it was: a
    container created again would lose the mixin.

    Raises:
        SystemExit: When the mixin did not run, or the kit list changed.
    """
    name = fastsandbox.unique_name("example-kits-in-place")
    async with client.create(name, kit=base) as sandbox, sandbox.running():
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

    `add_to` commits the container to an image, then creates it again with the longer kit
    list: the work in progress is kept, and the sandbox keeps its identity. The new
    container needs a session of its own, hence a second `sandbox.running()` block.

    Raises:
        SystemExit: When the mixin did not run, the work was lost, or the kit list did not
            grow.
    """
    name = fastsandbox.unique_name("example-kits-swap")
    async with client.create(name, kit=base) as sandbox:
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
    async with client.create(name, kit=base) as sandbox:
        async with sandbox.running():
            before = await prepare(sandbox)
            await mixed.load_images(sandbox.client)
            await sandbox.add_kit_artifact(artifacts[1])
            if not (await state(sandbox)).marker:
                raise SystemExit("error: the mixin did not run")
            print("by hand, in place: the artifact of the mixin installed")

            # The swap names the new container and gives the complete kit list.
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

    The daemon lists the kits of a sandbox in a label of its container, a JSON array.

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
