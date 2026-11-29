"""What a program reads of the daemon to watch it, and the few things it changes on it.

A program that supervises Docker Sandboxes reads the daemon itself, not only
its sandboxes. The example connects with a client configured before it
connects, then reads the health and version of the daemon, its settings and
log levels, the disk it uses, the state of the network policy, its internal
state and diagnostics, and the resources and the VM metrics of a sandbox
created with limits.

It needs the daemon running for the current user. One setting and one log
level are changed, then restored to what they were, also on an error: the
settings are those of the user, shared by every sandbox and by the `sbx` CLI,
so the example leaves them as it found them, and checks that it did. The
sandbox is deleted when the example ends: nothing is left behind.

Run it with:

    just example daemon
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import fastsandbox

if TYPE_CHECKING:
    from fastsandbox import Client, Daemon

CPUS = 1
"""Virtual CPUs of the sandbox of the example."""

MEMORY = "2g"
"""Memory limit of the sandbox of the example, in `sbx` notation."""

WATCHED = (
    "sailor_guest_mem_total_pages",
    "sailor_guest_mem_available_pages",
    "sailor_guest_net_rx_bytes_total",
    "sailor_guest_net_tx_bytes_total",
    "sailor_guest_oom_kill_total",
)
"""Metric families shown, out of the many the VM exposes.

The memory of the guest, its network traffic, the processes the kernel killed
for memory.
"""

SETTING = "sandbox.disk.dockerVolume"
"""The setting changed then restored, as the live tests of the library do."""

SETTING_VALUE = "12g"
"""Its value while it is changed."""

LOG_TARGET = "proxy"
"""The log category changed then restored."""

REQUEST_TIMEOUT = 30.0
"""Deadline of ordinary requests, in seconds."""

LONG_OPERATION_TIMEOUT = 20 * 60.0
"""Deadline of long operations (creations, image pulls), in seconds."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect with explicit options.
    # Every option of `connect()` has a default; a program that runs unattended states them:
    # the socket, the deadline of ordinary requests, that of long operations (creations,
    # image pulls, commands without a deadline of their own), and what to do with an API
    # version the library was not checked against. Past a deadline, a call raises
    # `SandboxTimeoutError`; with `"strict"`, the default, named here, a daemon whose API
    # version lies outside the range the library was checked against raises
    # `UnsupportedVersionError` here rather than being misread later. The socket is the one
    # `connect()` finds by itself, given explicitly: a program that drives the daemon of
    # another user, or a test daemon, gives its own.
    socket = fastsandbox.default_socket_path()
    if socket is None:
        raise SystemExit("error: no state directory to find the socket in")
    client = await fastsandbox.connect(
        socket,
        timeout=REQUEST_TIMEOUT,
        long_operation_timeout=LONG_OPERATION_TIMEOUT,
        version_policy="strict",
    )
    if client.socket_path != socket:
        raise SystemExit("error: connected to another socket")
    # The socket by name only: its full path holds the home directory.
    print(f"connected to {socket.name} of the state directory of the user")
    low, high = fastsandbox.SUPPORTED_API
    print(f"this release of fastsandbox speaks the daemon API from {low} up to {high}, excluded")

    # 2. Read the health, the settings, the log levels, the disk usage and the policy.
    # Each is a request of its own to the daemon, and none of them changes anything.
    await report(client)

    # 3. Change a setting and a log level, then restore both, also on an error.
    # Both are those of the user, shared by every sandbox and by the `sbx` CLI: the example
    # puts back what it found in `finally` blocks, and checks that it did.
    await changed_and_restored(client.daemon)

    # 4. Read the internal state and the diagnostics, for a support report.
    # Their shapes are not stable, and secrets show there as `***`.
    await internals(client.daemon)

    # 5. Create a sandbox with CPU and memory limits, and read its resources and metrics.
    # The limits are set at creation and read back; the sandbox is deleted with its block.
    await sandbox_with_limits(client)


async def report(client: Client) -> None:
    """Reads the health, the changed settings, the log levels, the disk usage and the policy.

    Each is a request of its own to the daemon, through the handles of the client:
    `client.daemon` for the daemon itself, `client.policy` for the network policy.
    """
    daemon = client.daemon
    # The health answered at connection time is `client.health`; `health()` asks again, as a
    # program that watches the daemon does periodically, and `info()` gives the version and
    # build information, the API socket among them.
    health = await daemon.health()
    state = "healthy" if health.is_healthy else health.status
    print(f"daemon {health.version} (API {health.api_version}), {state}")
    info = await daemon.info()
    served = Path(info.api_socket).name if info.api_socket else "a socket it does not report"
    print(f"the daemon serves its API on {served}")

    # The settings that differ from their default, and where they come from: the user, or
    # the remote configuration of Docker.
    settings = await daemon.settings()
    changed = [setting for setting in settings if setting.value != setting.default]
    print(f"{len(settings)} settings, {len(changed)} of them changed from their default:")
    for setting in changed:
        print(f"  {setting.key} = {setting.value} ({setting.source or 'unknown source'})")
    # One level per category of the logs of the daemon.
    for target, level in (await daemon.log_levels()).items():
        print(f"log level of {target}: {level}")

    # The disk taken by each kind of resource of the daemon (images, containers, volumes), in
    # bytes: how many of them there are, how many are in use, and how much of that disk could
    # be reclaimed.
    for summary in (await daemon.disk_usage()).summaries:
        print(
            f"disk: {summary.resource_type:<14} {summary.total_count:>3} "
            f"({summary.active} in use), {size(summary.size)}, "
            f"{size(summary.reclaimable)} reclaimable"
        )

    # The network policy is set up once, with the `sbx` CLI; a program only reads whether
    # it was, and never sets it up itself.
    policy = client.policy
    setup = "to be set up with the sbx CLI" if await policy.setup_needed() else "set up"
    print(f"network policy: {setup}, {len(await policy.profiles())} profiles")


async def changed_and_restored(daemon: Daemon) -> None:
    """Changes `SETTING` and the log level of `LOG_TARGET`, then restores both.

    Both are restored also when a change fails, and checked once restored: the settings
    and log levels are those of the user, shared by every sandbox and by the `sbx` CLI.

    Raises:
        SystemExit: When the setting or the log levels were not restored.
    """
    # The setting as it is, and where its value comes from, read before the change: the
    # restoration depends on it. A setting is overridden with any JSON value, and the answer is
    # the setting as it now is. The restoration runs in `finally`, whether the change succeeded
    # or not: a change the daemon applied before failing would stay otherwise. A default value
    # is restored by removing the override, any other by setting it again, so that its
    # `source` comes back too.
    before = await daemon.setting(SETTING)
    try:
        changed = await daemon.set_setting(SETTING, SETTING_VALUE)
    finally:
        if before.source == "default":
            await daemon.unset_setting(SETTING)
        else:
            await daemon.set_setting(SETTING, before.value)
    # Restored means the same value from the same source: a default value set as an override
    # of the user would not be.
    after = await daemon.setting(SETTING)
    if (after.value, after.source) != (before.value, before.source):
        raise SystemExit(f"error: {SETTING} was not restored")
    print(
        f"{SETTING}: {before.value} ({before.source or '?'}), "
        f"set to {changed.value} ({changed.source or '?'}), "
        f"restored to {after.value} ({after.source or '?'})"
    )

    # The log levels are shared too, changed and restored the same way: the level read first
    # is set again whatever happened to the change, and all the levels are compared after.
    levels = await daemon.log_levels()
    previous = levels.get(LOG_TARGET)
    if previous is None:
        raise SystemExit("error: no log level for the proxy")
    try:
        await daemon.set_log_level(LOG_TARGET, "debug")
        during = await daemon.log_levels()
    finally:
        await daemon.set_log_level(LOG_TARGET, previous)
    if await daemon.log_levels() != levels:
        raise SystemExit("error: the log levels were not restored")
    print(
        f"log level of {LOG_TARGET}: {previous}, set to {during.get(LOG_TARGET, '?')}, "
        f"restored to {previous}"
    )


async def internals(daemon: Daemon) -> None:
    """Shows the top-level parts of the internal state and of the diagnostics report.

    Their shapes are not stable, and secrets show there as `***`: a program reads them for
    a support report, not for its logic.
    """
    # Only the keys are printed: the shapes change between versions of the daemon, so a
    # program reads them as JSON, never as types.
    print(f"internal state: {keys(await daemon.debug_state())}")
    print(f"diagnostics: {keys(await daemon.diagnostics())}")


async def sandbox_with_limits(client: Client) -> None:
    """Creates a sandbox with CPU and memory limits.

    Then reads what the daemon records of them and what its VM reports. The kit cache of
    the client forges the `shell` kit without the `sbx` CLI on first use: the daemon pulls
    the image of the kit once, then it takes a few seconds. The `async with` block deletes
    the sandbox on the way out, and `sandbox.running()` keeps it running meanwhile: the VM
    reports metrics while it runs only.
    """
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")
    # The limits go in the creation request, as `sbx create --cpus --memory` gives them. The
    # kit declares no credential, so the daemon withholds none.
    name = fastsandbox.unique_name("example-daemon")
    async with (
        client.create(name, kit=package, cpus=CPUS, memory=MEMORY) as sandbox,
        sandbox.running(),
    ):
        # The limits are set at creation, and read back from the sandbox.
        info = await sandbox.inspect()
        cpus = info.cpus if info.cpus is not None else "?"
        print(f"{info.name}: {cpus} CPU, {info.memory or '?'} of memory")

        # The metrics of its virtual machine, in the Prometheus text format: one sample per
        # line, named by its family, comments starting with `#`.
        metrics = await sandbox.vm_metrics()
        samples = [
            line for line in metrics.splitlines() if line.strip() and not line.startswith("#")
        ]
        families = {re.split(r"[{ ]", line, maxsplit=1)[0] for line in samples}
        print(f"VM metrics: {len(samples)} samples in {len(families)} families, among them:")
        for line in samples:
            if line.startswith(WATCHED):
                print(f"  {line}")


def size(count: int) -> str:
    """`count` bytes in the largest binary unit that keeps a whole part."""
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    value, unit = count, 0
    while value >= 1024 and unit < len(units) - 1:
        value //= 1024
        unit += 1
    return f"{value} {units[unit]}"


def keys(value: Any) -> str:
    """The keys of a JSON object, comma-separated; nothing for another value."""
    return ", ".join(value) if isinstance(value, dict) else ""


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, the
    # `finally` blocks above restore the setting and the log level, and the `async with`
    # blocks remove the sandbox on the way out.
    fastsandbox.run(main())
