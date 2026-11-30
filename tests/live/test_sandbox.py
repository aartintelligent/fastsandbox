"""A shell sandbox, end to end."""

from __future__ import annotations

import asyncio
import contextlib

import fastsandbox
from fastsandbox.exceptions import NotFoundError
from fastsandbox.models import (
    EventKind,
    RuleChange,
)


async def test_a_shell_sandbox_end_to_end(client: fastsandbox.Client) -> None:
    events = await client.events.subscribe_live()
    async with client.create(fastsandbox.unique_name("live"), kit="shell") as sandbox:
        async with sandbox.running():
            info = await sandbox.inspect()
            assert info.is_running

            output = await sandbox.exec("echo $GREETING; id -u", env={"GREETING": "hello"})
            assert output.ok
            assert output.stdout.splitlines()[0] == "hello"

            await sandbox.write_file("/tmp/live.txt", "dummy content\n")
            assert await sandbox.read_text("/tmp/live.txt") == "dummy content\n"

            session = await sandbox.attach(["cat"])
            collected = await session.collect("piped through cat\n")
            assert collected.ok
            assert collected.stdout == b"piped through cat\n"

            interactive = await sandbox.attach("read line; echo got:$line; echo err >&2")
            await interactive.write("abc\n")
            await interactive.close_stdin()
            chunks = [chunk async for chunk in interactive]
            assert b"got:abc" in b"".join(c.data for c in chunks if c.stream == "stdout")
            assert b"err" in b"".join(c.data for c in chunks if c.stream == "stderr")
            assert await interactive.wait(10) == 0

            denied = await sandbox.deny_hosts("example.org")
            assert denied.is_applied
            # An HTTP rule given no path covers every path, which the daemon accepts.
            await client.policy.apply_all(
                RuleChange.deny_http("api.example.org")
                .with_methods("POST")
                .for_sandbox(sandbox.name)
            )
            rules = await sandbox.network_rules()
            assert any("example.org" in rule.resources for rule in rules)
            assert any("api.example.org" in rule.resources for rule in rules)

            async with await sandbox.ssh_tunnel() as tunnel:
                banner = await asyncio.wait_for(tunnel.read(), 10)
                assert banner.startswith(b"SSH-2.0-")

        lifecycle = []
        async with events:
            async for event in events:
                if event.kind is EventKind.SANDBOX_LIFECYCLE and event.is_about(sandbox.name):
                    lifecycle.append(event.action)
                if lifecycle:
                    break
        assert lifecycle


async def test_a_block_leaves_a_sandbox_that_took_its_name(client: fastsandbox.Client) -> None:
    name = fastsandbox.unique_name("live")
    async with client.create(name, kit="shell") as sandbox:
        # Another program deletes the sandbox of the block and creates its own of that name.
        await sandbox.delete(force=True)
        other = await client.create(name, kit="shell")
        other_id = (await other.inspect()).id
    try:
        # The daemon refused the deletion by identifier, a conflict the block takes for nothing
        # to delete: the sandbox of the other program stays.
        assert (await other.inspect()).id == other_id
    finally:
        with contextlib.suppress(NotFoundError):
            await other.delete(force=True, expected_id=other_id)
