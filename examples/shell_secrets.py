"""Secrets given to a shell sandbox through the socket, and what its proxy does with them.

A program that lets the code it runs call an API (a token of one of its users,
a key of its own) gives the sandbox a secret this way: the sandbox reaches the
service with a credential it never holds. The program pushes it to the daemon,
and the proxy of the sandbox writes it into the requests that go to its hosts;
the code inside never sees the value, and cannot send it anywhere else.

The example pushes two custom secrets with dummy values, one for a public
echo service and one for another host, then sends requests from the sandbox
to the echo service with a placeholder in the `Authorization` header. The
service answers with the headers it received: the proxy writes the value of
the echo secret in place of its placeholder, and leaves the placeholder of the
other one as it is, since the request does not go to its host. The sandbox
never holds a value: not in its environment, not in its files. The secrets
stay with the sandbox through a restart, an update without custom secrets
leaves them, and an empty list removes them.

Then comes a proxied key (`ProxiedKey`), the custom secret of an API key made
by the library: the sandbox is created with its placeholder in a variable, as
an agent reads its key, and the proxy writes the key in its place once it is
pushed. Then the credentials of services that `sbx` knows (`github`, `openai`,
…), as `sbx secret set <service> --sandbox` gives them: the daemon records
where each comes from, and the sandbox keeps the fixed placeholders it was
created with (`GH_TOKEN` for GitHub), never a value.

Each update gets the answer of the daemon (`CredentialsOutcome`), which names
the credentials it withholds: those a kit of the sandbox declares and the
daemon does not authorize, whose values the proxy then never injects. The
shell kit declares none, so the daemon withholds nothing, which the example
checks. A program that holds its secrets as `pydantic.SecretStr` hands them to
the library as they are, the second secret shows it.

It needs the daemon running for the current user, and reaches
`postman-echo.com` over plain HTTP from the sandbox. Every value is a dummy
one, and only those leave the machine. Everything goes through the socket: no
`sbx secret` command, nothing stored by the CLI, no stored secret of the user
read or changed, and the secrets go with the sandbox, deleted at the end. The
requests are sent by the `get` command of `common/programs/tools.py`, copied
into the sandbox.

Run it with:

    just example shell-secrets
"""

from __future__ import annotations

import json
import os
import sys
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import SecretStr

import fastsandbox
from fastsandbox import ProxiedKey
from fastsandbox.exceptions import InvalidRequestError
from fastsandbox.models import (
    CredentialSource,
    CredentialsUpdate,
    CustomSecret,
    ServiceCredential,
)

if TYPE_CHECKING:
    from fastsandbox import Sandbox

PROGRAMS = Path(__file__).parent / "common" / "programs"
"""The scripts of the examples run inside sandboxes, standard library only."""

TOOLS_SCRIPT = "/tmp/example-tools.py"
"""Where the tools script is copied in the sandbox."""

TOOLS = ["python3", TOOLS_SCRIPT]
"""The command that runs the tools script once it is copied into the sandbox."""

ECHO_HOST = "postman-echo.com"
"""Public service answering with the headers it received."""

OTHER_HOST = "api.example.com"
"""Host of the second secret, which the requests of the example never reach."""

ECHO_VALUE = "example-dummy-value-not-a-secret"
"""Dummy value of the secret of the echo service."""

ECHO_ENV = "EXAMPLE_ECHO_KEY"
"""Environment variable the echo secret names for its placeholder."""

OTHER_VALUE = "example-other-dummy-value"
"""Dummy value of the secret of the other host."""

PROXIED_VALUE = "example-proxied-dummy-value"
"""Dummy value of the proxied key."""

PROXIED_ENV = "EXAMPLE_PROXIED_KEY"
"""Environment variable of the sandbox that holds the placeholder of the proxied key."""

GITHUB_VALUE = "example-github-dummy-value"
"""Dummy value of the GitHub credential."""

OPENAI_VALUE = "example-openai-dummy-value"
"""Dummy value of the OpenAI credential."""

OPENAI_SOURCE = "EXAMPLE_OPENAI_SOURCE"
"""Source recorded for the OpenAI credential.

An environment variable, as the CLI declares the credentials it stores.
"""

CANARY = "/tmp/example-search-canary"
"""File the search of the values must find, to show that it reads files."""

SEARCH_TIMEOUT = 120.0
"""How long the search of the values through the files may take, in seconds."""


class Received(StrEnum):
    """What the echo service received in place of a placeholder."""

    ECHO_VALUE = "the value of the echo secret"
    OTHER_VALUE = "the value of the other secret"
    PROXIED_VALUE = "the value of the proxied key"
    PLACEHOLDER = "the placeholder, unchanged"
    OTHER = "something else"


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

    # 3. Make a proxied key, before the sandbox exists.
    # A `ProxiedKey` is an API key for the hosts it names, with a placeholder the library
    # generates; its value stays in the native extension and only travels to the daemon.
    # `for_service()` takes the hosts from the kits of a package instead, those they inject
    # the key of a service into, `api.anthropic.com` for `anthropic` and the `claude` kit:
    # the `shell` kit declares no service, so it is refused before anything is sent.
    key = ProxiedKey(PROXIED_ENV, [ECHO_HOST], PROXIED_VALUE)
    print(f"a proxied key for {', '.join(key.hosts)}, read from {key.env}")
    try:
        ProxiedKey.for_service(package, "anthropic", "ANTHROPIC_API_KEY", PROXIED_VALUE)
    except InvalidRequestError as error:
        print(f"no key for a service the shell kit does not declare: {error}")
    else:
        raise SystemExit("error: a key was made for a service no kit declares")

    # 4. Create the sandbox, with the placeholder of the key in its environment.
    # Its name is unique to this run, so that two runs never meet. `with_proxied_key()` sets
    # the placeholder in the variable of the key, for the sandbox and every command run in
    # it; the key itself is pushed later, once it is needed. The `async with` block deletes
    # the sandbox on the way out, stopped first if it runs, whatever happens, Ctrl-C
    # included: a sandbox left behind would stay on the daemon of the user, with its
    # secrets. The secrets the daemon holds for the sandbox go with it: nothing was stored
    # anywhere else.
    name = fastsandbox.unique_name("example-secrets")
    request = package.request(name).with_proxied_key(key)
    print(f"creating sandbox {name}", file=sys.stderr)
    creation = client.create(name, kit=package, request=request)
    async with creation as sandbox:
        # The kit declares these credentials, and no bindings file authorizes them: the
        # daemon gives the sandbox none of their values. The `shell` kit declares none.
        if creation.created and creation.created.withheld:
            print(
                "the daemon withholds the credentials the kit declares: "
                f"{', '.join(creation.created.withheld)}",
                file=sys.stderr,
            )

        # The daemon stops a sandbox about 30 seconds after its last session closes:
        # `running()` holds one until step 7 restarts the sandbox.
        async with sandbox.running():
            # 5. Copy the HTTP client into the sandbox.
            # A sandbox runs Linux whatever the host, and the `shell` kit ships Python 3: a
            # script of the standard library runs there as it is. Its `get` command sends HTTP
            # requests through the proxy of the sandbox.
            tools = (PROGRAMS / "tools.py").read_bytes()
            await sandbox.write_file(TOOLS_SCRIPT, tools, mode=0o755)
            print("tools copied into the sandbox", file=sys.stderr)

            # 6. Push two custom secrets, and see what the echo service and the sandbox hold.
            # The proxy writes a value in place of its placeholder in the requests to the hosts
            # of the secret, and nowhere else; the sandbox never holds it.
            echo = await custom_secrets(sandbox)

        # 7. Restart the sandbox, and send the placeholder again.
        # The daemon keeps the secrets of a sandbox through a restart. The session of step 5
        # is released first, so that nothing holds the sandbox running once it stops; a new
        # session starts it again, without a new push.
        await sandbox.stop()
        async with sandbox.running():
            await check_received(sandbox, echo, Received.ECHO_VALUE)
            print("after a stop and a start, without a new push: still the value")

            # 8. Push updates without custom secrets, then with an empty list of them.
            # An update without custom secrets leaves them; an empty list removes them all.
            await updates(sandbox, echo)

            # 9. Push the proxied key, and see where the proxy writes it.
            # The keys replace the custom secrets of the sandbox, as any list of them does: this
            # step comes once the custom secrets are gone.
            await proxied_key(sandbox, key)

            # 10. Give the sandbox credentials of services `sbx` knows, then take them back.
            # Dummy values, for this sandbox only: the stored secrets of the user are neither read
            # nor changed.
            await services(sandbox)


async def custom_secrets(sandbox: Sandbox) -> str:
    """Pushes two custom secrets, and checks what the echo service receives and the sandbox holds.

    A custom secret is a value, the hosts it is for, and a placeholder: the program in the
    sandbox puts the placeholder where the credential goes, and the proxy replaces it in
    the requests to those hosts only. Returns the placeholder of the echo secret.

    Raises:
        SystemExit: When the daemon withholds a secret, the echo service receives
            something else, or the sandbox holds a value.
    """
    # The placeholders are what the sandbox sees; the values only travel over the socket,
    # to the daemon.
    echo = f"sbx-cs-echo{os.getpid()}"
    other = f"sbx-cs-other{os.getpid()}"
    secret = CustomSecret.new([ECHO_HOST], echo, ECHO_VALUE, env_name=ECHO_ENV)
    # A value a program logs by mistake shows masked; reading it takes an explicit
    # `get_secret_value()`.
    length = len(secret.value.get_secret_value())
    print(f"the value of the echo secret, as a log prints it: {secret.value} ({length} characters)")
    # A secret the program holds as a `pydantic.SecretStr` is handed over as it is: nothing
    # exposes its value on the way, until the request the extension sends the daemon.
    held = SecretStr(OTHER_VALUE)
    # `env_name` records a variable for the placeholder too, which the daemon does not set,
    # as this step shows below. The custom secrets of an update replace those of the sandbox
    # as a whole: one update carries all of them.
    secrets = (
        CredentialsUpdate()
        .with_custom_secret(secret)
        .with_custom_secret(CustomSecret.new([OTHER_HOST], other, held))
    )
    # The update goes to the daemon over the socket, which hands the values to the proxy of
    # this sandbox. Its answer names the credentials it withholds.
    outcome = await sandbox.push_credentials(secrets)
    print(f"pushed two custom secrets with dummy values, for {ECHO_HOST} and {OTHER_HOST}")
    if outcome.withheld:
        raise SystemExit(f"error: the daemon withholds {outcome.withheld}")
    print(
        f"the daemon answers {outcome.message or 'nothing'!r} and withholds nothing: "
        "the shell kit declares no credential"
    )

    # The same header, with one placeholder or the other: only the placeholder of a secret
    # of `ECHO_HOST` is replaced.
    await check_received(sandbox, echo, Received.ECHO_VALUE)
    print(f"{ECHO_HOST} received the value of its secret in place of the placeholder")
    await check_received(sandbox, other, Received.PLACEHOLDER)
    print(f"it received the placeholder of the {OTHER_HOST} secret unchanged")

    environment = (await sandbox.exec(["env"], check=True)).stdout
    # The search runs as root, so that no file escapes it, and must find a file written for
    # it: an empty answer then means that no file holds a value, not that none was read.
    canary = f"example-search-canary-{os.getpid()}"
    await sandbox.write_file(CANARY, f"{canary}\n")
    search = [
        "grep",
        "-rlsF",
        "--exclude-dir=proc",
        "--exclude-dir=sys",
        "--exclude-dir=dev",
        *("-e", ECHO_VALUE, "-e", OTHER_VALUE, "-e", canary),
        "/",
    ]
    # `grep` exits with a non-zero code when a file cannot be read: its output is read as it
    # is, without `check=True`.
    files = await sandbox.exec(search, user="root", timeout=SEARCH_TIMEOUT)
    found = files.stdout.splitlines()
    if any(value in environment for value in (ECHO_VALUE, OTHER_VALUE)):
        raise SystemExit("error: a value is in the environment of the sandbox")
    if found != [CANARY]:
        raise SystemExit(
            f"error: the search of the files of the sandbox found {found}, not only {CANARY}"
        )
    print("the sandbox holds neither value: not in its environment, not in its files")
    # `env_name` is recorded with the secret, but the daemon puts no such variable in the
    # environment of an execution.
    if any(line.startswith(f"{ECHO_ENV}=") for line in environment.splitlines()):
        raise SystemExit(f"error: {ECHO_ENV} is in the environment")
    print(f"no {ECHO_ENV} variable either, although the secret names it")
    return echo


async def updates(sandbox: Sandbox, echo: str) -> None:
    """Pushes updates without custom secrets, then with an empty list of them.

    The first leaves the secrets as they are, the second removes them: the echo service
    then receives the placeholder `echo` unchanged.

    Raises:
        SystemExit: When the echo service receives something else.
    """
    # An update that carries no custom secrets, a service credential for instance, leaves
    # them as they are: `custom_secrets` is `None`, and left out of the request.
    await sandbox.push_credentials(CredentialsUpdate())
    await check_received(sandbox, echo, Received.ECHO_VALUE)
    print("after an update without custom secrets: still the value")

    # An empty list replaces them all with none: this is how a program takes its custom
    # secrets back.
    await sandbox.push_credentials(CredentialsUpdate().without_custom_secrets())
    await check_received(sandbox, echo, Received.PLACEHOLDER)
    print("after an update with an empty list: the placeholder, unchanged")


async def proxied_key(sandbox: Sandbox, key: ProxiedKey) -> None:
    """Pushes `key`, checks where the proxy writes it, then takes it back.

    The sandbox holds the placeholder of the key in its variable since its creation;
    `push_proxied_keys()` gives the proxy the key, which it writes in place of the
    placeholder in the requests to the hosts of the key, whatever the network rules allow.
    The keys replace the custom secrets of the sandbox, as any list of custom secrets does:
    one call carries every key, which is why this step comes once the custom secrets are
    gone. An empty list of custom secrets takes the key back.

    Raises:
        SystemExit: When the variable does not hold the placeholder, the daemon withholds
            the key, the echo service receives something else, or the sandbox holds the
            value.
    """
    placeholder = await environment(sandbox, PROXIED_ENV)
    if placeholder != key.placeholder:
        raise SystemExit(f"error: {PROXIED_ENV} holds {placeholder!r}, not the placeholder")
    print(f"the sandbox was created with the placeholder of the key in {PROXIED_ENV}")

    outcome = await sandbox.push_proxied_keys(key)
    if outcome.withheld:
        raise SystemExit(f"error: the daemon withholds {outcome.withheld}")
    await check_received(sandbox, key.placeholder, Received.PROXIED_VALUE)
    print(f"{ECHO_HOST} received the proxied key in place of the placeholder of {PROXIED_ENV}")
    env = (await sandbox.exec(["env"], check=True)).stdout
    if PROXIED_VALUE in env:
        raise SystemExit("error: the proxied key is in the environment of the sandbox")
    print("the sandbox holds the placeholder only, never the key")

    await sandbox.push_credentials(CredentialsUpdate().without_custom_secrets())
    await check_received(sandbox, key.placeholder, Received.PLACEHOLDER)
    print("after an update with an empty list: the placeholder of the key, unchanged")


async def services(sandbox: Sandbox) -> None:
    """Gives `sandbox` service credentials with dummy values, then takes them back.

    The first is given the way `sbx secret set <service> --sandbox` does, the second with
    an explicit source; what the daemon records and what the sandbox holds are checked at
    each step. They are the credentials of this sandbox only, never the stored secrets of
    the user.

    Raises:
        SystemExit: When the daemon withholds or records something else, or the sandbox
            holds a value.
    """
    # The sandbox was created with fixed placeholders for the services `sbx` knows:
    # `GH_TOKEN` for GitHub.
    placeholder = await environment(sandbox, "GH_TOKEN")
    print(f"the sandbox was created with the placeholder GH_TOKEN={placeholder or '(none)'}")

    # `push_service_secret` is the shortcut of `sbx secret set github --sandbox`: a value,
    # and a source the CLI names after the sandbox (`CredentialsUpdate.with_sandbox_secret`).
    outcome = await sandbox.push_service_secret("github", GITHUB_VALUE)
    print(
        f"the daemon answers {outcome.message or 'nothing'!r} to the github credential, "
        f"sources updated: {outcome.credential_source_updates_applied}, "
        f"withholding {outcome.withheld}"
    )
    # The same by hand: the value of the service, and the source the daemon records for it,
    # here an environment variable of the host.
    explicit = (
        CredentialsUpdate()
        .with_service_credential("openai", OPENAI_VALUE)
        .with_credential_source("openai", CredentialSource.env(OPENAI_SOURCE))
    )
    outcome = await sandbox.push_credentials(explicit)
    if outcome.withheld:
        raise SystemExit(f"error: the daemon withholds {outcome.withheld}")
    # The description of the sandbox lists the sources the daemon records, never the values.
    recorded = (await sandbox.inspect()).credential_sources
    for service, source in recorded.items():
        print(f"the daemon records the {service} credential, from {source}")
    if sorted(recorded) != ["github", "openai"]:
        raise SystemExit(f"error: unexpected credential sources: {recorded}")
    env = (await sandbox.exec(["env"], check=True)).stdout
    if any(value in env for value in (GITHUB_VALUE, OPENAI_VALUE)):
        raise SystemExit("error: a service credential is in the environment of the sandbox")
    if await environment(sandbox, "GH_TOKEN") != placeholder:
        raise SystemExit("error: GH_TOKEN changed")
    print("the sandbox still holds the same placeholder, and neither value")

    # `remove_service_secret` is the shortcut of `sbx secret rm github --sandbox`
    # (`CredentialsUpdate.without_sandbox_secret`); by hand, an empty value and the source
    # removed.
    await sandbox.remove_service_secret("github")
    taken_back = CredentialsUpdate(
        credential_values=[ServiceCredential.cleared("openai")]
    ).without_credential_source("openai")
    await sandbox.push_credentials(taken_back)
    recorded = (await sandbox.inspect()).credential_sources
    if recorded:
        raise SystemExit(f"error: credentials left: {recorded}")
    print("both taken back: the daemon records no credential any more")


async def environment(sandbox: Sandbox, name: str) -> str | None:
    """The value of the environment variable `name` in an execution of `sandbox`."""
    env = (await sandbox.exec(["env"], check=True)).stdout
    prefix = f"{name}="
    return next(
        (line.removeprefix(prefix) for line in env.splitlines() if line.startswith(prefix)), None
    )


async def check_received(sandbox: Sandbox, placeholder: str, expected: Received) -> None:
    """Sends the placeholder to the echo service, and fails unless it received `expected`.

    Raises:
        SystemExit: When the echo service received something else.
    """
    received, header = await receives(sandbox, placeholder)
    if received is not expected:
        raise SystemExit(
            f"error: the echo service received {received} ({header!r}), not {expected}"
        )


async def receives(sandbox: Sandbox, placeholder: str) -> tuple[Received, str | None]:
    """What the echo service receives for `Authorization: Bearer <placeholder>`.

    The request is sent from the sandbox, through its proxy, as every request of a program
    inside is: the proxy sees the header on its way to the echo service. The result also
    holds the bearer value the service saw, if any.

    Raises:
        SystemExit: When the echo service does not answer with JSON.
    """
    url = f"http://{ECHO_HOST}/headers"
    command = [*TOOLS, "get", url, "Authorization", f"Bearer {placeholder}"]
    output = await sandbox.exec(command, check=True)
    try:
        echo = json.loads(output.stdout)
    except ValueError:
        raise SystemExit("error: the echo service does not answer with JSON") from None
    header = echo.get("headers", {}).get("authorization")
    bearer = (
        header.removeprefix("Bearer ")
        if isinstance(header, str) and header.startswith("Bearer ")
        else None
    )
    if bearer == ECHO_VALUE:
        return Received.ECHO_VALUE, bearer
    if bearer == OTHER_VALUE:
        return Received.OTHER_VALUE, bearer
    if bearer == PROXIED_VALUE:
        return Received.PROXIED_VALUE, bearer
    if bearer == placeholder:
        return Received.PLACEHOLDER, bearer
    return Received.OTHER, bearer


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
