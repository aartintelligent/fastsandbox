"""The images the daemon holds, as a program manages them.

Sandboxes start from images the daemon holds: those of the kits, and the
templates saved from sandboxes. The example lists the images, pulls one while
following its progress, pulls it again waiting for the outcome, reads its
details, and shows what an unknown image gives: `exists()` and the local
metadata answer for it, `export()` raises `NotFoundError`.

The image pulled is the one of the `shell` kit, `docker.io/sbx/shell`, as `sbx`
pulls it. It needs the daemon running for the current user, and reaches the
registry of that image. When its `latest` tag was not on the daemon before,
the example removes the tag at the end, so that the daemon holds what it held.
Saving a sandbox as an image, exporting and loading it are in
`shell-templates`.

Run it with:

    just example images
"""

from __future__ import annotations

import sys

import fastsandbox
from fastsandbox import NotFoundError

KIT_IMAGE = "docker.io/sbx/shell:latest"
"""The image pulled by the example, as `sbx` pulls the `shell` kit."""

UNKNOWN = "example-no-such-image:latest"
"""An image that does not exist."""

LISTED = 5
"""Images listed, out of all the daemon holds."""

MIB = 1 << 20
"""Bytes in a mebibyte."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # Pulls are long operations: their deadline is the `long_operation_timeout` of the
    # client, 15 minutes by default, not the 30 seconds of ordinary requests.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)
    images = client.images

    # 2. List the images of the daemon, the largest first.
    # The list holds every image, untagged ones included; `reference` names each, and
    # `agent` the agent of the kit an image belongs to.
    held = sorted(await images.list(), key=lambda image: image.size or 0, reverse=True)
    total = sum(image.size or 0 for image in held)
    print(f"{len(held)} images, {total // MIB} MiB in all")
    for image in held[:LISTED]:
        agent = f", agent {image.agent}" if image.agent else ""
        print(f"  {image.reference:<70} {(image.size or 0) // MIB:>6} MiB{agent}")

    # 3. Note whether the kit image is already there, to leave the daemon as it was.
    # The images of the daemon are shared by every sandbox of the user: a tag this program
    # adds, it removes; an image held before the run stays as it was.
    had = await images.exists(KIT_IMAGE)
    print(f"{KIT_IMAGE}: {'already held' if had else 'not held yet'}")
    try:
        # 4. Pull the image, following its progress as it happens.
        # The daemon streams the progress as the registry answers, one line per event. A pull
        # it refuses outright raises at `pull_stream()`; a failure once the stream has started
        # comes as a line that holds its `error`, rather than raising, so each line is read
        # for one. The stream is closed with its block.
        lines, last = 0, ""
        async with await images.pull_stream(KIT_IMAGE) as progress:
            async for line in progress:
                if line.error is not None:
                    raise SystemExit(f"error: pull failed: {line.error}")
                lines += 1
                # Layers report the same status many times: print each change once.
                status = line.status or ""
                if status != last:
                    print(f"  pull: {status}")
                    last = status
        print(f"pulled {KIT_IMAGE}: {lines} progress lines")

        # 5. Pull it again, waiting for the outcome.
        # What a program that needs the image, and not the progress, calls. `pull()` raises
        # instead: an `ApiError` for a pull the registry refuses, an `OperationFailedError`
        # for a failure reported during the pull. The layers are held now: nothing to
        # download.
        await images.pull(KIT_IMAGE)
        print("pulled again, waiting for the outcome: nothing to download")

        # 6. Read the details of the image.
        # `inspect()` gives what a sandbox of the image runs as; the local metadata say
        # whether it is a snapshot saved on this daemon, as a template is.
        inspect = await images.inspect(KIT_IMAGE)
        metadata = await images.local_metadata(KIT_IMAGE)
        print(
            f"{KIT_IMAGE}: id {inspect.id}, agent {inspect.agent or 'none'}, "
            f"user {inspect.user or 'default'}, entrypoint {inspect.entrypoint}, "
            f"a local snapshot: {metadata.local_snapshot}"
        )

        # 7. Ask the same of an image that does not exist.
        # `exists()` says no, `export()` raises `NotFoundError`, a typed error a program
        # catches without reading messages, and the local metadata are the defaults rather
        # than an error.
        if await images.exists(UNKNOWN):
            raise SystemExit(f"error: {UNKNOWN} exists")
        try:
            await images.export(UNKNOWN)
        except NotFoundError:
            pass
        else:
            raise SystemExit("error: an unknown image was exported")
        metadata = await images.local_metadata(UNKNOWN)
        print(
            f"{UNKNOWN}: does not exist, its export is not found, its local metadata "
            f"the defaults (a local snapshot: {metadata.local_snapshot})"
        )
    finally:
        # 8. Leave the daemon as it was, whatever happened.
        # The tag the example pulled is removed only when it was not there before: an image
        # the user held stays.
        if not had and await images.exists(KIT_IMAGE):
            await images.remove(KIT_IMAGE)
            print(f"removed the {KIT_IMAGE} tag the example added")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `finally` above removes the tag the example added on the way out.
    fastsandbox.run(main())
