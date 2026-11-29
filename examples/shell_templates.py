"""A shell sandbox saved as an image, a new sandbox started from it, the image moved as a file.

A template is a sandbox frozen as an image: whatever was installed or written
in it, new sandboxes start from there instead of the bare kit. The example
works as `sbx template save`, `sbx create -t` and `sbx template load` do. The
first sandbox gets a file, is stopped and saved (`Sandbox.save`); the second
starts from the saved image (the `template` of its creation request, with
`PullPolicy.NEVER`: the image is on this host only), its request stored as
JSON and replayed, and finds the file. The image is then exported to
`target/templates/` of the repository, removed, and loaded back from the file
(`Images.load_file`), the way a template moves to another host.

It needs the daemon running for the current user. Both sandboxes, the image
and its file are removed at the end, also on an error: nothing is left behind.

Run it with:

    just example shell-templates
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import fastsandbox
from fastsandbox import CreateRequest
from fastsandbox.models import PullPolicy

EXPORTS = Path(__file__).resolve().parent.parent / "target" / "templates"
"""Directory of the exported images, in the build output of the repository."""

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
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")

    # The tag of the image and its file are of this run only.
    tag = f"example-snapshot-{os.getpid()}:v1"
    archive = EXPORTS / f"example-snapshot-{os.getpid()}.tar"
    try:
        # 3. Save a sandbox as an image.
        # The sandbox is used in a session, then stopped before it is saved, so that its file
        # system is at rest. `save()` returns the identifier of the image and its full tag;
        # the sandbox itself is deleted with its block, and the image stays.
        first = fastsandbox.unique_name("example-template-source")
        async with client.create(first, kit=package) as sandbox:
            async with sandbox.running():
                await sandbox.write_file(SAVED_FILE, SAVED_TEXT)
            await sandbox.stop()
            saved = await sandbox.save(tag)
        print(f"saved {first} as {saved.tag} ({saved.image_id})")

        # 4. Start a second sandbox from the image, through a request stored as JSON.
        # A creation request is plain data: an application can store it, in its database for
        # instance, and replay it under another name. `template` names the image to start
        # from, and `PullPolicy.NEVER` keeps the daemon from looking for it in a registry: it
        # is on this daemon only. `client.create(..., request=...)` names the sandbox.
        stored = (
            package.request("{{name}}")
            .model_copy(update={"template": tag, "pull_policy": PullPolicy.NEVER})
            .model_dump_json()
        )
        second = fastsandbox.unique_name("example-template-copy")
        request = CreateRequest.model_validate_json(stored)
        async with (
            client.create(second, kit=package, request=request) as sandbox,
            sandbox.running(),
        ):
            text = (await sandbox.exec(["cat", SAVED_FILE], check=True)).stdout
            if text != SAVED_TEXT:
                raise SystemExit(f"error: the new sandbox holds {text!r}")
            print(f"{sandbox.name} starts from the image and holds {SAVED_FILE}")

        # 5. Move the image as a file, the way a template goes to another host.
        # `export()` gives the archive as bytes, in the `docker save` format; `load_file()`
        # loads it from a file of the host, on this daemon or another.
        images = client.images
        data = await images.export(tag)
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_bytes(data)
        print(f"exported to a file of {len(data) // MIB} MiB")
        await images.remove(tag)
        if await images.exists(tag):
            raise SystemExit("error: the image is still there")
        print("image removed from the daemon")
        await images.load_file(archive)
        if not await images.exists(tag):
            raise SystemExit("error: the image did not come back")
        print(f"loaded back from the file: {tag} is there again")
    finally:
        # 6. Remove the image and its file, whatever happened.
        # A saved image stays on the daemon until it is removed, as any other image: the
        # sandboxes created from it are gone, not the image.
        if await client.images.exists(tag):
            await client.images.remove(tag)
            print(f"removed the image {tag}")
        archive.unlink(missing_ok=True)


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks and the `finally` above remove what the example created on the
    # way out.
    fastsandbox.run(main())
