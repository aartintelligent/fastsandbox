"""A shell sandbox saved as an image, a new sandbox started from it, the image moved as a file.

A program that prepares an environment once (dependencies installed, a project
built, a cache warmed) and starts many sandboxes from it, on this host or on
others, keeps it as a template: a sandbox frozen as an image, from which each
new sandbox starts, without doing the work again. The example works as
`sbx template save`, `sbx create -t` and `sbx template load` do. The first
sandbox gets a file, is stopped and saved (`Sandbox.save`); the second starts
from the saved image (the `template` of its creation request, with
`PullPolicy.NEVER`: the image is on this host only), its request stored as
JSON and replayed, and finds the file. The image is then exported to
`examples/target/templates/` chunk by chunk, as the daemon streams it
(`Images.export_stream`), removed, and loaded back from the file
(`Images.load_file`), the way a template moves to another host.

It needs the daemon running for the current user. Both sandboxes, the image
and its file are removed at the end, also on an error or Ctrl-C: nothing is
left behind.

Run it with:

    just example shell-templates
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import fastsandbox
from fastsandbox import CreateRequest
from fastsandbox.models import PullPolicy

EXPORTS = Path(__file__).parent / "target" / "templates"
"""Directory of the exported images, in the output directory of the examples."""

SAVED_FILE = "/home/agent/saved.txt"
"""The file the first sandbox holds when it is saved."""

SAVED_TEXT = "written before the save\n"
"""What that file says."""

MIB = 1 << 20
"""Bytes in a mebibyte."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, checks the health and the API version
    # of the daemon, and raises `DaemonUnavailableError` when it is not running. One client
    # serves the whole program: it opens a connection per request.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Take the package of the `shell` kit.
    # The daemon cannot resolve a kit by its name: it creates a sandbox from a kit package.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds; the package is kept on
    # disk for the next runs.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")

    # The image and its file are named after this run, so that two runs never meet.
    tag = f"example-snapshot-{os.getpid()}:v1"
    archive = EXPORTS / f"example-snapshot-{os.getpid()}.tar"
    try:
        # 3. Save a sandbox as an image.
        # The `async with` block deletes the sandbox on the way out, stopped first if it
        # runs, whatever happens, Ctrl-C included. The daemon stops a sandbox about 30
        # seconds after its last session closes: `running()` holds one while the file is
        # written. The sandbox is stopped before it is saved, as the audit of
        # `sbx template save` does: its session closes first, so that nothing holds it
        # running, then the stop waits for the container to end. `save()` commits the
        # container to an image tagged `tag`, which holds the changes made inside it, and
        # returns the identifier of the image and its full tag. The image outlives the
        # sandbox: it belongs to the daemon, not to the sandbox.
        first = fastsandbox.unique_name("example-template-source")
        print(f"creating sandbox {first}", file=sys.stderr)
        creation = client.create(first, kit=package)
        async with creation as sandbox:
            # The kit declares these credentials, and no bindings file authorizes them: the
            # daemon gives the sandbox none of their values. The `shell` kit declares none.
            if creation.created and creation.created.withheld:
                print(
                    "the daemon withholds the credentials the kit declares: "
                    f"{', '.join(creation.created.withheld)}",
                    file=sys.stderr,
                )
            async with sandbox.running():
                await sandbox.write_file(SAVED_FILE, SAVED_TEXT)
            await sandbox.stop()
            saved = await sandbox.save(tag)
        print(f"saved {first} as {saved.tag} ({saved.image_id})")

        # 4. Start a second sandbox from the image, through a request stored as JSON.
        # A creation request is plain data: an application can store it, as JSON in its
        # database for instance, and replay it under another name. The request of the
        # package names its kit; `template` replaces the image the sandbox starts from, and
        # `PullPolicy.NEVER` keeps the daemon from looking for it in a registry: it is on
        # this host only. `client.create(..., request=...)` names the sandbox, and deletes it
        # with its block, whatever happens.
        stored = (
            package.request("{{name}}")
            .model_copy(update={"template": tag, "pull_policy": PullPolicy.NEVER})
            .model_dump_json()
        )
        second = fastsandbox.unique_name("example-template-copy")
        request = CreateRequest.model_validate_json(stored)
        print(f"creating sandbox {second} from the image {tag}", file=sys.stderr)
        creation = client.create(second, kit=package, request=request)
        async with creation as sandbox, sandbox.running():
            # The kit declares these credentials, and no bindings file authorizes them: the
            # daemon gives the sandbox none of their values.
            if creation.created and creation.created.withheld:
                print(
                    "the daemon withholds the credentials the kit declares: "
                    f"{', '.join(creation.created.withheld)}",
                    file=sys.stderr,
                )
            text = (await sandbox.exec(["cat", SAVED_FILE], check=True)).stdout
            if text != SAVED_TEXT:
                raise SystemExit(f"error: the new sandbox holds {text!r}")
            print(f"{sandbox.name} starts from the image and holds {SAVED_FILE}")

        # 5. Move the image as a file, the way a template goes to another host.
        # `export_stream()` gives the archive in the `docker save` format chunk by chunk, as
        # the daemon sends it: it is written to the file as it comes, never held whole in
        # memory, as an archive of hundreds of megabytes would be (`export()` gives it as
        # bytes). `load_file()` loads it from a file of the host, on this daemon or another.
        # The archive names its tag: the image comes back under the same one.
        images = client.images
        archive.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        file = await asyncio.to_thread(archive.open, "wb")
        try:
            async with await images.export_stream(tag) as export:
                async for chunk in export:
                    size += len(chunk)
                    await asyncio.to_thread(file.write, chunk)
        finally:
            await asyncio.to_thread(file.close)
        print(f"image exported to {archive}", file=sys.stderr)
        print(f"exported to a file of {size // MIB} MiB, chunk by chunk")
        await images.remove(tag)
        if await images.exists(tag):
            raise SystemExit("error: the image is still there")
        print("image removed from the daemon")
        await images.load_file(archive)
        if not await images.exists(tag):
            raise SystemExit("error: the image did not come back")
        print(f"loaded back from the file: {tag} is there again")
    finally:
        # 6. Remove the image and its file, whatever happened, Ctrl-C included.
        # A saved image stays on the daemon of the user until it is removed, as any other
        # image: the sandboxes created from it are gone, not the image. It is only there when
        # a step got as far as saving it.
        if await client.images.exists(tag):
            await client.images.remove(tag)
            print(f"removed the image {tag}")
        archive.unlink(missing_ok=True)


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks and the `finally` above remove what the example created on the
    # way out.
    fastsandbox.run(main())
