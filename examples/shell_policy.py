"""The policy beyond the hosts of one sandbox: global rules, failures, host paths, prompts.

`shell-network` shows the hosts of one sandbox; this example shows the rest of
the policy: global rules, protocols, rules removed by identifier, failures the
daemon reports inside a success, hosts a rule cannot name, the reload of the
policy, permissions on host paths, and the stream of approval prompts. A
program that administers Docker Sandboxes for a team (a policy kept as code, a
tool that opens a host for a job and closes it after) works at this level: it
changes the rules every sandbox shares, and must leave them as it found them,
whatever happens.

- A **global** rule applies to every sandbox. The example adds one, a deny of
  TCP to a host of the reserved `.invalid` domain, which no real traffic
  reaches, checks it, then removes it by identifier on every way out, a failed
  check or Ctrl-C included: the global policy ends as it began.
- The daemon answers a batch of rule changes with HTTP 200 and reports a
  failed change inside: `RuleChangeResult.is_applied` and `check()` tell it.
- A host a rule cannot name is refused by the library, as the CLI refuses
  it, with its reason (`HostPattern`, `InvalidHostPatternError`), and so is a
  change that names one, before anything is sent (`InvalidRequestError`, not
  the `InvalidInputError` of the daemon): a bare `*`, a bare IPv6 address, and
  the URL and path forms the daemon would store but never apply.
- A rule scoped to a sandbox, for a host or for an HTTP method and path, is
  removed through that sandbox: the global removal does not find it.
- A host path permission (`Sandbox.allow_host_path`) is a grant, listed with
  the runtime mounts of the sandbox, not a mount.
- Approval prompts (`Prompts.subscribe`) start with a `synced` line; an
  unknown prompt cannot be answered.

It needs the daemon running for the current user. The network policy is
shared by every sandbox of the user: each global rule the example adds is
removed by its identifier, also on an error or Ctrl-C, and the rules of its
sandbox go with it. The host directory it grants is made for the run and
removed at the end: nothing is left behind.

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
from fastsandbox import InvalidHostPatternError, NotFoundError, SandboxError
from fastsandbox.exceptions import InvalidInputError, InvalidRequestError, OperationFailedError
from fastsandbox.models import HostPattern, NetworkCheck, Protocol, RuleChange

if TYPE_CHECKING:
    from fastsandbox import Client, Policy, Sandbox
    from fastsandbox.models import CreatedRule

GLOBAL_HOST = "example-global-rule.invalid"
"""Host of the global rule, in a domain reserved to never resolve."""

SANDBOX_HOST = "example-sandbox-rule.invalid"
"""Host allowed for the sandbox only."""

REFUSED_HOSTS = ("*", "2001:db8::1", "https://api.example.com", "api.example.com/v1")
"""Hosts a rule cannot name: a bare `*`, a bare IPv6 address, a URL, a host with a path."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user, and read the policy as it stands.
    # `client.policy` covers every rule: the global ones apply to every sandbox, the others
    # are scoped to one. Governance, when active, means that an organization policy governs
    # the rules.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)
    policy = client.policy
    rules = await policy.rules()
    global_rules = sum(1 for rule in rules.rules if rule.scope == "global")
    governance = "active" if rules.governance_active else "inactive"
    print(f"{len(rules.rules)} rules, {global_rules} of them global, governance {governance}")

    # 2. Add a global rule, check it, and remove it by identifier.
    # A change without `for_sandbox()` is global: it applies to every sandbox of the user,
    # now and later. The example removes it by the identifier its creation returned once
    # the check is done, whatever the check gives, Ctrl-C included: the global policy ends
    # as it began.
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
    # The daemon reads its policy again from what it stores; the rules stay as they are.
    await policy.refresh()
    print("policy reloaded")

    # 6. Take the package of the `shell` kit, and create a sandbox from it.
    # The daemon cannot resolve a kit by its name: it creates a sandbox from a kit package.
    # The kit cache of the client forges it without the `sbx` CLI on first use: the daemon
    # pulls the image of the kit once, then it takes a few seconds; the package is kept on
    # disk for the next runs. The `async with` block deletes the sandbox on the way out,
    # stopped first if it runs, whatever happens, Ctrl-C included, and the daemon removes
    # the rules scoped to it at the same time, those a failed step left behind included.
    # The daemon stops a sandbox about 30 seconds after its last session closes, and
    # refuses a host path grant to a stopped one: `running()` holds a session for the block.
    print("forging the shell kit without the sbx CLI", file=sys.stderr)
    package = await client.package("shell")
    name = fastsandbox.unique_name("example-policy")
    print(f"creating sandbox {name}", file=sys.stderr)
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

    The rule is removed once the check is done, also when the check fails or Ctrl-C
    cancels it: the global policy ends as it began. The error of the check comes first:
    should the removal fail too, its error is printed, and the error of the check is the
    one raised.

    Raises:
        SystemExit: When the policy allows the denied host.
    """
    # A deny without `for_sandbox()` is global. It denies TCP and UDP unless its protocols
    # are given: TCP alone here. The daemon answers with the identifier of each rule it
    # created, which the removal names.
    change = RuleChange.deny(GLOBAL_HOST).with_protocols(Protocol.TCP)
    results = await policy.apply_all(change)
    created = [rule for result in results for rule in result.created]
    for rule in created:
        protocols = ", ".join(rule.protocols)
        print(f"global rule {rule.rule_id} added: deny {rule.resource} over {protocols}")
    try:
        # `check()` asks the daemon what it would decide for a connection, without making
        # one, and which rule decides: the rule just added.
        check = await policy.check(NetworkCheck.host(f"{GLOBAL_HOST}:443"))
        if check.allowed:
            raise SystemExit(f"error: {GLOBAL_HOST} is allowed")
        print(f"check of {GLOBAL_HOST}:443: denied by {check.rule or 'a rule'}")
    except BaseException:
        # The check failed, or Ctrl-C cancelled it: the rule is removed all the same, and
        # the error of the check stays the one raised.
        try:
            await remove_global_rule(policy, created)
        except SandboxError as error:
            print(f"cannot remove the global rule: {error}", file=sys.stderr)
        raise
    await remove_global_rule(policy, created)


async def remove_global_rule(policy: Policy, created: list[CreatedRule]) -> None:
    """Removes the rules `created` from the global policy, by identifier.

    By identifier rather than by host: a rule of the same host the user had before the
    example is left alone.
    """
    for rule in created:
        await policy.remove_rule(rule.rule_id)
    print("global rule removed by identifier")


async def failed_change(policy: Policy) -> None:
    """Asks for the removal of a rule that does not exist.

    The daemon answers a batch of changes with HTTP 200, and reports a failed change inside:
    `apply()` returns a result per change, failed or not, whose `is_applied` and `check()`
    tell it, where `apply_all()` would raise `OperationFailedError` on the first that
    failed. A program that sends a batch reads each.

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
    `InvalidRequestError`, its own refusal, where `InvalidInputError` would be the daemon's:
    the daemon, which would store the URL and path forms and never apply them, leaving
    reachable the host they seem to name, receives none of them. Should one be accepted,
    its rule is removed before the example fails: the global policy ends as it began.

    Raises:
        SystemExit: When a host is accepted, reaches the daemon, or a rule is accepted.
    """
    # `HostPattern` reads a host as the CLI reads it, without the daemon: a leading `**`
    # label stands for any number of labels, and a port narrows the rule to it. A program
    # checks the hosts it is given this way before it writes a rule. A text that names no host
    # raises `InvalidHostPatternError`, a `ValueError`, whose `reason` says why.
    accepted = HostPattern("**.example.com:443")
    print(f"host accepted: {accepted}; the CLI forms also take ?, [12], IPv4, CIDR and [IPv6]:port")
    for host in REFUSED_HOSTS:
        try:
            HostPattern(host)
        except InvalidHostPatternError as refused:
            print(f"host refused: {refused.pattern!r}, {refused.reason}")
        else:
            raise SystemExit(f"error: {host} was accepted as a host")
    # A change that names one is refused by the library the same way, not by the daemon: the
    # daemon, which would accept the URL form and never apply it, receives nothing.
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


async def sandbox_rule(policy: Policy, sandbox: Sandbox) -> None:
    """Adds sandbox rules, shows that the global removal misses them, and removes them.

    `SANDBOX_HOST` is allowed for `sandbox`, through the shortcut of its handle, and
    listed; its global removal fails, and its removal through the sandbox succeeds. Then an
    HTTP rule, narrowed to a method and a path, goes the same way. Both would go with the
    sandbox anyway: a program that keeps its sandbox removes what it no longer needs.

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
    # The daemon looks for a rule in the scope the removal names: the global policy has no
    # rule of that identifier, and the removal fails there.
    try:
        await policy.remove_rule(rule_id)
    except SandboxError as error:
        print(f"its global removal fails: {error}")
    else:
        raise SystemExit("error: the global removal found a sandbox rule")
    (await sandbox.remove_network_rule(rule_id)).check()
    print("removed through the sandbox")

    # An HTTP rule, narrowed to a method and a path, for this sandbox only: `for_sandbox()`
    # scopes a change of `client.policy` to it.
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

    The path must exist on the host: the daemon refuses another one. A grant mounts
    nothing: it permits the sandbox to use the path, and shows with the runtime mounts of
    its description. The directory is removed afterwards, whatever happens.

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

    The real path, the symbolic links of the temporary directory resolved, since the grant
    names the directory itself: on macOS the temporary directory is reached through a
    symbolic link.
    """
    directory = tempfile.mkdtemp(prefix=f"example-host-path-{os.getpid()}-")
    return os.fspath(Path(directory).resolve())


async def prompts(client: Client) -> None:
    """Reads the prompt stream until its `synced` line, and answers a prompt that does not exist.

    The stream gives the pending prompts, then a `synced` line, then the new prompts as
    they are raised. It never ends on its own: leaving its `async with` block closes it,
    which unsubscribes. A prompt is answered with the identifier of one of its options; an
    unknown prompt is not found.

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
    # global rule is removed on the way out of its check, and the `async with` blocks above
    # delete the sandbox, its rules with it.
    fastsandbox.run(main())
