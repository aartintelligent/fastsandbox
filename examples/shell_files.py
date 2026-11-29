"""Files in and out of a shell sandbox, from one file to whole directories.

The example writes a configuration file and an executable script, copies a
directory of the host into the sandbox and back, and moves tar archives as
they are, for a program that stores or streams them itself. Every transfer
goes through the socket, as a tar archive the daemon extracts or builds:
nothing of the host is mounted, and the sandbox sees only what is copied.

It needs the daemon running for the current user. The project it copies is
made under a temporary directory of the host, removed at the end with the
sandbox: nothing is left behind.

Run it with:

    just example shell-files
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import fastsandbox
from fastsandbox import NotFoundError

SUM_SCRIPT = """#!/bin/sh
awk '{ s += $1 } END { print s }' "$1" > /tmp/project/result.txt
"""
"""A script that sums the numbers of a file into `/tmp/project/result.txt`."""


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

    # 3. Make a small project on the host: `project/src/data.txt`, three numbers to sum.
    # It is copied into the sandbox at step 6; the `finally` block below removes it,
    # whatever happens.
    host = Path(tempfile.mkdtemp(prefix="example-files-"))
    project = host / "project"
    (project / "src").mkdir(parents=True)
    (project / "src" / "data.txt").write_text("1\n2\n3\n")
    print(f"project written in {project}", file=sys.stderr)
    try:
        # 4. Create the sandbox, and keep it running during the transfers.
        # The `shell` kit declares no credential, so the daemon withholds none. A transfer to
        # or from a stopped sandbox raises `ConflictError`, and the daemon stops a sandbox
        # about 30 seconds after its last session closes: the session of `sandbox.running()`
        # keeps it running, and the `async with` block deletes it on the way out, also when
        # a step fails or Ctrl-C is pressed.
        async with (
            client.create(fastsandbox.unique_name("example-files"), kit=package) as sandbox,
            sandbox.running(),
        ):
            # 5. Write a single file, read it back, then write an executable script.
            # A string is written as UTF-8, replacing any file there, owned by root with mode
            # 0644 unless `mode` says otherwise. The directory must exist: the daemon
            # extracts into it, and answers a missing one with a server error.
            await sandbox.write_file("/tmp/settings.toml", 'level = "debug"\n')
            settings = await sandbox.read_text("/tmp/settings.toml")
            print(f"settings.toml: {settings}", end="")
            # A script needs its mode: written with 0755, it runs as a program, without `sh`
            # in front of it.
            await sandbox.write_file("/tmp/sum.sh", SUM_SCRIPT, mode=0o755)
            # A path that does not exist is not found, a typed error as any other.
            try:
                await sandbox.read_file("/tmp/no-such-file")
            except NotFoundError:
                print("a file that does not exist: not found")
            else:
                raise SystemExit("error: a file that does not exist was read")

            # 6. Copy the host directory in: it lands under its own name, /tmp/project.
            # `upload_dir()` packs it as a tar archive, which the daemon extracts into an
            # existing directory of the sandbox, symbolic links as links; the script then
            # works on the copy.
            await sandbox.upload_dir(project, "/tmp")
            await sandbox.exec(["/tmp/sum.sh", "/tmp/project/src/data.txt"], check=True)

            # 7. Copy it back, results included, under ./back/project.
            # `download_dir()` creates the host directory when missing, and skips any entry
            # that would land outside it.
            await sandbox.download_dir("/tmp/project", host / "back")
            result = (host / "back" / "project" / "result.txt").read_text()
            print(f"sum computed in the sandbox: {result.strip()}")

            # 8. Move the same directory as a tar archive, kept as bytes.
            # The archive the daemon sends, untouched: a program that stores the results, or
            # streams them on, needs no copy on the disk of the host. Its entries are named
            # after the last part of the path, `project/...`; it is extracted elsewhere, into
            # a directory created first, as the daemon answers a missing one with a server
            # error.
            archive = await sandbox.download_archive("/tmp/project")
            await sandbox.exec(["mkdir", "-p", "/tmp/copy"], check=True)
            await sandbox.upload_archive("/tmp/copy", archive)
            copied = await sandbox.exec(["cat", "/tmp/copy/project/result.txt"], check=True)
            print(
                f"archive of {len(archive)} bytes extracted again: "
                f"result.txt reads {copied.stdout.strip()}"
            )
    finally:
        # 9. Remove the project of the host, whatever happened.
        shutil.rmtree(host, ignore_errors=True)


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
