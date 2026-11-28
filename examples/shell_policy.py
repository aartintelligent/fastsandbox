"""The policy beyond the hosts of one sandbox: global rules, failures, host paths, prompts.

`shell-network` shows the hosts of one sandbox; this example shows the rest of
the policy: global rules, protocols, rules removed by identifier, failures the
daemon reports inside a success, the reload of the policy, permissions on host
paths, and the stream of approval prompts.

- A **global** rule applies to every sandbox. The example adds one, a deny of
  TCP to a host of the reserved `.invalid` domain, which no real traffic
  reaches, checks it, then removes it by identifier: whatever happens, the
  global policy ends as it began.
- The daemon answers a batch of rule changes with HTTP 200 and reports a
  failed change inside: `RuleChangeResult.is_applied` and `check()` tell it.
- A host a rule cannot name is refused by the library, as the CLI refuses
  it, before anything is sent (`InvalidRequestError`, not the
  `InvalidInputError` of the daemon): a bare `*`, a bare IPv6 address, and
  the URL and path forms the daemon would store but never apply.
- A rule scoped to a sandbox, for a host or for an HTTP method and path, is
  removed through that sandbox: the global removal does not find it.
- A host path permission (`Sandbox.allow_host_path`) is a grant, listed with
  the runtime mounts of the sandbox, not a mount.
- Approval prompts (`Prompts.subscribe`) start with a `synced` line; an
  unknown prompt cannot be answered.

It needs the daemon running for the current user. The network policy is
shared by every sandbox of the user: each global rule the example adds is
removed by its identifier, also on an error, and the rules of its sandbox go
with it. The host directory it
grants is made for the run and removed at the end: nothing is left behind.

Run it with:

    just example shell-policy
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox import NotFoundError, SandboxError
from fastsandbox.exceptions import InvalidInputError, InvalidRequestError, OperationFailedError
from fastsandbox.models import NetworkCheck, Protocol, RuleChange

if TYPE_CHECKING:
    from fastsandbox import Client, Policy, Sandbox

GLOBAL_HOST = "example-global-rule.invalid"
"""Host of the global rule, in a domain reserved to never resolve."""

SANDBOX_HOST = "example-sandbox-rule.invalid"
"""Host allowed for the sandbox only."""

REFUSED_HOSTS = ("*", "2001:db8::1", "https://api.example.com", "api.example.com/v1")
"""Hosts a rule cannot name: a bare `*`, a bare IPv6 address, a URL, a host with a path."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user, and read the policy as it stands.
    # `client.policy` covers every rule, global and scoped to a sandbox, and says whether an
    # organization policy governs them.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)
    policy = client.policy
    rules = await policy.rules()
    global_rules = sum(1 for rule in rules.rules if rule.scope == "global")
    governance = "active" if rules.governance_active else "inactive"
    print(f"{len(rules.rules)} rules, {global_rules} of them global, governance {governance}")

    # 2. Add a global rule, check it, and remove it by identifier.
    # A change without `for_sandbox()` is global: it applies to every sandbox of the user,
    # now and later. The example removes it by the identifier its creation returned, in a
    # `finally` block: the global policy ends as it began.
    await global_rule(policy)

    # 3. Ask for a change that fails, and read the failure inside the success.
    # The daemon answers a batch of changes with HTTP 200, and reports inside it the changes
    # that failed.
    await failed_change(policy)

    # 4. Ask for rules the library refuses before anything is sent.
    # The library checks the hosts of a rule as the `sbx` CLI does: the daemon never receives
    # a host it would store and never apply.
    await refused_hosts(policy)

    # 5. Reload the policy.
    # The daemon reads its policy again; the rules stay as they are.
    await policy.refresh()
    print("policy reloaded")

    # 6. Create a sandbox, for the rules and the host path of one sandbox.
    # The kit cache of the client forges the `shell` kit without the `sbx` CLI on first
    # use: the daemon pulls the image of the kit once, then it takes a few seconds. The
    # `async with` block deletes the sandbox on the way out, and the daemon its rules with
    # it; `sandbox.running()` keeps it running meanwhile.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")
    name = fastsandbox.unique_name("example-policy")
    async with client.create(name, kit=package) as sandbox, sandbox.running():
        # 7. Add rules for this sandbox only, and remove them through it.
        # They go with the sandbox, and the global removal does not find them.
        await sandbox_rule(policy, sandbox)

        # 8. Grant the sandbox a path of the host, then revoke it.
        # A grant is listed with the runtime mounts of the sandbox; it is not a mount.
        await host_path(sandbox)

    # 9. Read the approval prompts, and answer one that does not exist.
    # A prompt is a request a sandbox raises for a human decision; the stream gives the
    # pending ones first, then a `synced` line.
    await prompts(client)


async def global_rule(policy: Policy) -> None:
    """Adds a global deny of TCP to `GLOBAL_HOST`, checks it, and removes it by identifier.

    A change without `for_sandbox()` is global: it applies to every sandbox of the user,
    now and later. The rule is removed by the identifier its creation returned, also when
    the check fails: the global policy ends as it began.

    Raises:
        SystemExit: When the policy allows the denied host.
    """
    change = RuleChange.deny(GLOBAL_HOST).with_protocols(Protocol.TCP)
    results = await policy.apply_all(change)
    created = [rule for result in results for rule in result.created]
    for rule in created:
        protocols = ", ".join(rule.protocols)
        print(f"global rule {rule.rule_id} added: deny {rule.resource} over {protocols}")
    try:
        # `check()` asks what the policy decides, and which rule decides it, without
        # sending anything to the host.
        check = await policy.check(NetworkCheck.host(f"{GLOBAL_HOST}:443"))
        if check.allowed:
            raise SystemExit(f"error: {GLOBAL_HOST} is allowed")
        print(f"check of {GLOBAL_HOST}:443: denied by {check.rule or 'a rule'}")
    finally:
        for rule in created:
            await policy.remove_rule(rule.rule_id)
        print("global rule removed by identifier")


async def failed_change(policy: Policy) -> None:
    """Asks for the removal of a rule that does not exist.

    The daemon answers a batch of changes with HTTP 200, and reports a failed change inside:
    `apply()` returns a result per change, whose `is_applied` and `check()` tell it, where
    `apply_all()` would raise `OperationFailedError` on the first that failed.

    Raises:
        SystemExit: When the failure is not reported.
    """
    results = await policy.apply(RuleChange.remove_rule("example-no-such-rule"))
    if not results:
        raise SystemExit("error: no result for the removal")
    result = results[0]
    if result.is_applied:
        raise SystemExit("error: a missing rule was removed")
    try:
        result.check()
    except OperationFailedError as error:
        print(f"removal of a missing rule: HTTP 200, the change failed: {error}")
    else:
        raise SystemExit("error: the failed change is a success")


async def refused_hosts(policy: Policy) -> None:
    """Shows the hosts a rule cannot name, each refused with its reason before it is sent.

    The library checks the hosts of a rule as the `sbx` CLI does, and raises
    `InvalidRequestError`: the daemon, which would store the URL and path forms and never
    apply them, leaving reachable the host they seem to name, receives none of them.
    Should one be accepted, its rule is removed before the example fails: the global policy
    ends as it began.

    Raises:
        SystemExit: When a host reaches the daemon, or a rule is accepted.
    """
    for host in REFUSED_HOSTS:
        try:
            results = await policy.apply(RuleChange.allow(host))
        except InvalidInputError:
            raise SystemExit(f"error: the rule for {host} reached the daemon") from None
        except InvalidRequestError as error:
            print(f"host refused before it was sent: {error}")
            continue
        for result in results:
            for created in result.created:
                await policy.remove_rule(created.rule_id)
        raise SystemExit(f"error: a rule for {host} was accepted")
    print("a rule names host, *.domain, **, host:port, an IPv4 address, a CIDR or [IPv6]:port")


async def sandbox_rule(policy: Policy, sandbox: Sandbox) -> None:
    """Adds sandbox rules, shows that the global removal misses them, and removes them.

    `SANDBOX_HOST` is allowed for `sandbox` and listed; its global removal fails, and its
    removal through the sandbox succeeds. Then an HTTP rule, narrowed to a method and a
    path, goes the same way. Both would go with the sandbox anyway: a program that keeps
    its sandbox removes what it no longer needs.

    Raises:
        SystemExit: When a rule is not created, not listed, or found by the global removal.
    """
    result = await sandbox.allow_hosts(SANDBOX_HOST)
    if not result.created:
        raise SystemExit("error: no rule created")
    rule_id = result.created[0].rule_id
    listed = await sandbox.network_rules()
    if not any(rule.id == rule_id and rule.is_for_sandbox(sandbox.name) for rule in listed):
        raise SystemExit("error: the rule is not listed for the sandbox")
    print(f"sandbox rule {rule_id} added: allow {SANDBOX_HOST}")
    try:
        await policy.remove_rule(rule_id)
    except SandboxError as error:
        print(f"its global removal fails: {error}")
    else:
        raise SystemExit("error: the global removal found a sandbox rule")
    (await sandbox.remove_network_rule(rule_id)).check()
    print("removed through the sandbox")

    # An HTTP rule, narrowed to a method and a path, for this sandbox only.
    http = (
        RuleChange.allow_http(SANDBOX_HOST)
        .with_methods("GET")
        .with_path("/v1/**")
        .for_sandbox(sandbox.name)
    )
    results = await policy.apply_all(http)
    ids = [created.rule_id for result in results for created in result.created]
    rule = next((rule for rule in await sandbox.network_rules() if rule.id in ids), None)
    if rule is None:
        raise SystemExit("error: the HTTP rule is not listed")
    targets = ", ".join(f"{target.host}{target.path or ''}" for target in rule.http_targets)
    print(f"HTTP rule {rule.id} added: {rule.decision} {','.join(rule.methods)} {targets}")
    for created_id in ids:
        (await sandbox.remove_network_rule(created_id)).check()
    print("HTTP rule removed through the sandbox")


async def host_path(sandbox: Sandbox) -> None:
    """Grants `sandbox` a host directory made for the run, then revokes it.

    The path must exist on the host: the daemon refuses another one. A grant is listed
    with the runtime mounts of the sandbox; it is not a mount. The directory is removed
    afterwards.

    Raises:
        SystemExit: When the grant is still listed once revoked.
    """
    path = host_directory()

    async def granted() -> bool:
        """Whether the runtime mounts of the sandbox list `path`."""
        info = await sandbox.inspect()
        return any(mount.host_path == path for mount in info.runtime_mounts)

    try:
        await sandbox.allow_host_path(path)
        print(f"host path granted, listed with the runtime mounts: {await granted()}")
        await sandbox.revoke_host_path(path)
        if await granted():
            raise SystemExit("error: the grant is still listed")
        print("revoked: no longer listed")
    finally:
        shutil.rmtree(path, ignore_errors=True)


def host_directory() -> str:
    """Makes an empty directory of the host for the run, and returns its real path.

    The real path, since the daemon compares the paths it grants as they are: on macOS the
    temporary directory is reached through a symbolic link.
    """
    directory = tempfile.mkdtemp(prefix=f"example-host-path-{os.getpid()}-")
    return os.fspath(Path(directory).resolve())


async def prompts(client: Client) -> None:
    """Reads the prompt stream until its `synced` line, and answers a prompt that does not exist.

    The stream gives the pending prompts, then a `synced` line, then the new prompts as
    they are raised; leaving its `async with` block closes it.

    Raises:
        SystemExit: When the stream ends before it is synced, or an unknown prompt is
            answered.
    """
    pending = 0
    async with await client.prompts.subscribe() as stream:
        async for event in stream:
            if event.is_synced:
                break
            pending += 1
        else:
            raise SystemExit("error: the prompt stream ended")
    print(f"prompt stream synced, {pending} prompts pending")
    try:
        await client.prompts.respond("example-no-such-prompt", "allow")
    except NotFoundError:
        print("an unknown prompt cannot be answered: not found")
    else:
        raise SystemExit("error: an unknown prompt was answered")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, the
    # `finally` blocks above remove the global rules, and the `async with` blocks the
    # sandbox, on the way out.
    fastsandbox.run(main())
