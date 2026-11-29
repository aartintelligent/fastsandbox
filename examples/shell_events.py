"""The daemon event stream: the replay of recent state, then live events only.

A program that shows or supervises sandboxes keeps its view up to date from
the events of the daemon. The full subscription first replays recent state,
which ends with a `sync` event: what the program needs to build its view. The
live subscription then gives only the events that follow, here those of a
sandbox created, used and deleted while the example follows it.

It needs the daemon running for the current user, and reaches `example.com`
from the sandbox once. The sandbox is deleted at the end, and nothing is left
behind.

Run it with:

    just example shell-events
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox import SandboxError
from fastsandbox.models import EventKind

if TYPE_CHECKING:
    from fastsandbox import Stream
    from fastsandbox.models import DaemonEvent

DELETION_TIMEOUT = 10.0
"""How long the deletion event is awaited once the sandbox is deleted, in seconds."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, checks the health and the API version
    # of the daemon, and raises `DaemonUnavailableError` when it is not running. One client
    # serves the whole program: it opens a connection per request.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)

    # 2. Take the package of the `shell` kit, before anything is followed.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")
    name = fastsandbox.unique_name("example-events")

    # 3. Replay the recent state, up to the sync marker.
    # `subscribe()` sends what the daemon knows first, then a `sync` event, then the live
    # events: a program builds its view from the first part and keeps it up to date with
    # the rest. The stream never ends on its own: leaving its `async with` block closes the
    # connection to the daemon.
    replayed = 0
    async with await client.events.subscribe() as replay:
        async for event in replay:
            if event.is_sync:
                break
            replayed += 1
    print(f"{replayed} events replayed before the sync marker")

    # 4. Subscribe to the live events, before the sandbox exists.
    # `subscribe_live()` sends only what happens from now on: what happened before it opens
    # comes in its replay, which it skips, so the example subscribes first to see the
    # creation of its sandbox. A task of its own reads the stream while the example works.
    events = await client.events.subscribe_live()
    follower = asyncio.create_task(follow(events, name))

    # 5. Create the sandbox, use it, delete it.
    # The `shell` kit declares no credential, so the daemon withholds none. Every connection
    # of the sandbox goes through the proxy of the daemon, which reports it as network
    # activity; the outcome of `curl` is not the point, so its exit code is not checked.
    # Leaving the block stops the sandbox and deletes it, each an event, also when a step
    # fails or Ctrl-C is pressed.
    async with client.create(name, kit=package) as sandbox, sandbox.running():
        await sandbox.exec(["curl", "-sS", "-o", "/dev/null", "https://example.com"])

    # 6. Wait for the deletion event.
    # It arrives shortly after the deletion itself; the follower is cancelled, and its
    # stream closed, when it does not come in time.
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(follower, DELETION_TIMEOUT)


async def follow(events: Stream[DaemonEvent], name: str) -> None:
    """Prints the events about the sandbox `name`, until its deletion.

    `kind` sorts an event into the families a program handles: the life cycle of a
    sandbox, its ports, its network activity, and the others, named by their
    `event_type`. The stream is closed when the follower ends, also when it is
    cancelled or the connection breaks.
    """
    async with events:
        try:
            async for event in events:
                # The stream carries the events of every sandbox of the user: the follower
                # keeps those of its own.
                if not event.is_about(name):
                    continue
                # An event of an unknown family is still printed, as a newer daemon may send
                # one.
                match event.kind:
                    case EventKind.SANDBOX_LIFECYCLE:
                        print(f"event: sandbox {event.action}")
                    case EventKind.SANDBOX_PORTS:
                        print(f"event: ports {event.action}")
                    case EventKind.POLICY_NETWORK:
                        print(f"event: network {event.action}")
                    case _:
                        print(f"event: {event.event_type} {event.action}")
                if event.action == "deleted":
                    return
        except SandboxError as error:
            # An error while reading, a dropped connection for instance, is raised by the
            # iteration. The example goes on without its events: they only illustrate it.
            print(f"event stream ended: {error}")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
