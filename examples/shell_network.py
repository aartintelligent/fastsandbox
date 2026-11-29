"""The network policy of one shell sandbox: its hosts, the proxy answer, checks and activity.

A program that runs untrusted code, or an agent, in a sandbox narrows what it
may reach: every connection a sandbox opens goes through a proxy that applies
the network policy of the daemon. The example asks a host from inside the
sandbox, denies it for this sandbox only and asks again: the proxy answers in
place of the host. It adds an HTTP rule narrowed to a method and a path, lists
the rules that apply to the sandbox, checks a host against the policy, and
reads the activity log of the proxy for the sandbox: what a program gives
unattended code, and reads back afterwards.

It needs the daemon running for the current user, and reaches `example.org`
from the sandbox. The rules are scoped to the sandbox and go away with it: the
global policy, shared by every sandbox of the user, is left as it was, and
nothing is left behind, also on an error or Ctrl-C.

Run it with:

    just example shell-network
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox.models import NetworkCheck, RuleChange

if TYPE_CHECKING:
    from fastsandbox import Sandbox

DENIED = "example.org"
"""A host the example denies."""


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

    # 3. Create the sandbox, and keep it running while its network is used.
    # The `async with` block deletes the sandbox on the way out, stopped first if it runs,
    # whatever happens, Ctrl-C included; the daemon removes the rules scoped to it at the
    # same time, those a failed step left behind included. The daemon stops a sandbox about
    # 30 seconds after its last session closes: `running()` holds one for the block. The
    # rules of the sandbox and the checks go through `client.policy`, or through the
    # sandbox for the shortcuts of one sandbox.
    name = fastsandbox.unique_name("example-network")
    print(f"creating sandbox {name}", file=sys.stderr)
    async with client.create(name, kit=package) as sandbox, sandbox.running():
        # 4. Ask the host, deny it for this sandbox only, and ask again.
        # `deny_hosts()` adds a rule scoped to the sandbox, for TCP and UDP: no other sandbox
        # sees it. Its result names the rules it created. The proxy applies it to the next
        # connection, without a restart of the sandbox, and answers in place of the host,
        # so that the program in the sandbox gets an answer rather than a hung connection.
        print(f"before: {DENIED} answers {await status(sandbox, DENIED)}")
        denied = await sandbox.deny_hosts(DENIED)
        print(f"denied with rule {denied.created[0].rule_id}, applied: {denied.is_applied}")
        print(f"after: the proxy answers {await status(sandbox, DENIED)}")

        # 5. Narrow a rule down to HTTP methods and paths.
        # `POST` under `/admin/` of `example.net` is denied, its other requests are not.
        # `client.policy` applies any change built with `RuleChange`; `for_sandbox()` scopes
        # it to this sandbox. Without it, the rule would be global, for every sandbox of the
        # user now and later. `apply_all()` raises `OperationFailedError` on the first change
        # the daemon reports as failed, which it does inside its HTTP 200 answer.
        http = await client.policy.apply_all(
            RuleChange.deny_http("example.net")
            .with_methods("POST")
            .with_path("/admin/**")
            .for_sandbox(sandbox.name)
        )
        print(f"HTTP rule {http[0].created[0].rule_id}")

        # 6. List the rules that apply to the sandbox, and check a host against the policy.
        # The rules scoped to the sandbox are those of steps 4 and 5. `check()` asks the
        # daemon what it would decide for a connection, and which rule decides, without
        # making one.
        for rule in await sandbox.network_rules():
            print(f"rule {rule.decision} on {rule.resources} ({', '.join(rule.actions)})")
        check = await client.policy.check(NetworkCheck.host("api.anthropic.com"))
        print(f"api.anthropic.com allowed: {check.allowed} (rule {check.rule})")

        # 7. Read what the sandbox reached, and what it was refused.
        # The activity log of the proxy holds the hosts every sandbox reached or was refused,
        # with a count; `for_sandbox()` keeps those of this one.
        log = (await client.policy.log()).for_sandbox(sandbox.name)
        for host in [*log.allowed_hosts, *log.blocked_hosts]:
            print(f"activity: {host.host} x {host.count_since}")

        # 8. Remove the rule of the denied host, by its host, as it was added.
        # The sandbox reaches the host again. The deletion of the sandbox would remove the
        # rule too; a program that keeps its sandbox takes back what it no longer needs.
        await sandbox.remove_hosts(DENIED)


async def status(sandbox: Sandbox, host: str) -> str:
    """The HTTP status `https://<host>` answers from inside `sandbox`, as `curl` reports it.

    `curl` prints the status it got and nothing else. Its exit code is not checked
    (`exec()` raises nothing without `check=True`): a refused connection makes it fail, and
    the status it prints is the point.
    """
    output = await sandbox.exec(
        ["curl", "-sS", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}", f"https://{host}"]
    )
    return output.stdout


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
