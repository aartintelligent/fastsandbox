"""The tasks the crates run to their end finish before the interpreter exits."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from fastsandbox import KitPackage
from fastsandbox.testing import FakeDaemon, Request, Response

PROGRAM = """
import asyncio, sys
import fastsandbox

async def main() -> None:
    client = await fastsandbox.connect(sys.argv[1])
    package = fastsandbox.KitPackage.open(sys.argv[2])
    # The creation is given up long before the daemon answers, and the program ends at once.
    try:
        async with asyncio.timeout(0.05):
            await client.create("job-1", kit=package)
    except TimeoutError:
        pass

asyncio.run(main())
"""
"""A program that gives a creation up, then exits."""

CREATION = 0.5
"""How long the fake daemon takes to create a sandbox, in seconds."""


async def test_a_creation_given_up_removes_its_sandbox_before_the_exit(
    daemon: FakeDaemon, package: KitPackage, tmp_path: Path
) -> None:
    @daemon.route("POST", "/sandbox")
    async def slow(request: Request) -> Response:
        await asyncio.sleep(CREATION)
        body = request.json()
        created = {
            "id": "sandbox-1",
            "name": body["name"],
            "agent": body["agent"],
            "status": "running",
            "workspace": "",
        }
        daemon.sandboxes[body["name"]] = {**created, "ports": [], "labels": {}, "request": body}
        return Response(200, lines=[{"result": created}])

    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-c", PROGRAM, str(daemon.socket_path), str(package.dir)
    )
    assert await process.wait() == 0
    # The crate read the creation to its end, then deleted the sandbox nobody took, by its
    # identifier, before the interpreter let the process go.
    [deletion] = daemon.requests_to("DELETE", "/sandbox/{name}")
    assert deletion.query["expected_id"] == "sandbox-1"
    assert daemon.sandboxes == {}
