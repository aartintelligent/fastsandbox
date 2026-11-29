# Credentials

Full page: https://aartintelligent.github.io/fastsandbox/client/credentials/

A sandbox reaches services with credentials it never holds: the program
pushes them to the daemon, and the proxy of the sandbox writes them into the
requests to their hosts. Inside, the sandbox only sees placeholders.

## API

| Call | What it does |
|---|---|
| `await sandbox.push_credentials(update: CredentialsUpdate) -> CredentialsOutcome` | sends custom secrets, service credentials and their sources |
| `await sandbox.push_service_secret(service, value) -> CredentialsOutcome` | the secret of a service `sbx` knows (`github`, `openai`…) for this sandbox, as `sbx secret set SERVICE --sandbox` |
| `await sandbox.remove_service_secret(service) -> CredentialsOutcome` | takes it back, as `sbx secret rm` |
| `await sandbox.push_proxied_keys(*keys: ProxiedKey) -> CredentialsOutcome` | gives the proxy keys of the program's own, set as placeholders at creation (`CreateRequest.with_proxied_key(key)`); replaces the custom secrets |

`ProxiedKey(env, hosts, value)` or `ProxiedKey.for_service(package, service, env, value)`,
`value` text or a `SecretStr` (as for the `Keys` of a spec)
(the hosts the kits of `package` declare for `service`; `InvalidRequestError` when none
does): its `placeholder`, `sbx-cs-…`, goes in the variable `env`; its value never comes
back to Python. Unlike a service credential, it does not depend on the daemon authorizing
the credential of a kit: it is the way to give an agent an API key of the program's own.
A `SandboxSpec` gives its keys this way (`KeySpec`, `with_agent_keys()`).

The daemon accepts an update even when it withholds it: `CredentialsOutcome.withheld`
names the services whose credential no kit of the sandbox is authorized, for which
the proxy injects nothing, a value just pushed included. `Created.withheld`, from the
creation, says the same for the credentials the kits declare.

`CustomSecret.new(targets: list[str], sentinel: str, value: str | SecretStr,
env_name: str | None = None)`: the proxy replaces the placeholder `sentinel`
with `value` in requests to `targets` only. `value` is a Pydantic
`SecretStr`, kept as it is when given one: masked in logs, `repr()` and JSON
dumps.

`CredentialsUpdate` (immutable builders, each returns a new update):

| Builder | Effect |
|---|---|
| `with_custom_secret(secret)` | the custom secrets of the update replace those of the sandbox |
| `without_custom_secrets()` | removes every custom secret of the sandbox |
| `with_service_credential(service, value)` | a credential value for a service |
| `with_credential_source(service, CredentialSource.env(name))` | the source the daemon records for it |
| `without_credential_source(service)` | removes a recorded source |
| `with_sandbox_secret(sandbox, service, value)` | what `push_service_secret()` sends |
| `without_sandbox_secret(service)` | what `remove_service_secret()` sends |

An update without custom secrets (`custom_secrets` is `None`, the default)
leaves the sandbox's custom secrets as they are. `ServiceCredential.cleared(service)`
clears one credential. `SandboxInfo.credential_sources` records where each
service credential comes from, never a value.

## Example

```python
import os

import fastsandbox
from fastsandbox import ProxiedKey
from fastsandbox.models import CredentialsUpdate, CustomSecret


async def main() -> None:
    client = await fastsandbox.connect()
    async with client.create(kit="shell") as sandbox, sandbox.running():
        secret = CustomSecret.new(
            ["api.example.com"],
            sentinel="example-placeholder",
            value=os.environ.get("EXAMPLE_TOKEN", "dummy-token"),
        )
        await sandbox.push_credentials(CredentialsUpdate().with_custom_secret(secret))
        # The program in the sandbox sends the placeholder; the proxy swaps it.
        await sandbox.exec(
            'curl -s -H "Authorization: Bearer example-placeholder" https://api.example.com/v1/me'
        )
        await sandbox.push_service_secret("github", os.environ.get("GH_TOKEN", "dummy"))
        print(sorted((await sandbox.inspect()).credential_sources))
        await sandbox.remove_service_secret("github")
        await sandbox.push_credentials(CredentialsUpdate().without_custom_secrets())

    # An API key of the program's own: a placeholder in the sandbox, the key for its hosts.
    package = await client.package("claude")
    key = ProxiedKey.for_service(
        package, "anthropic", "ANTHROPIC_API_KEY", os.environ["ANTHROPIC_API_KEY"]
    )
    request = package.request(fastsandbox.unique_name()).with_proxied_key(key)
    async with client.create(kit=package, request=request) as sandbox, sandbox.running():
        await sandbox.push_proxied_keys(key)


if __name__ == "__main__":
    fastsandbox.run(main())
```

## Gotchas

- Never print, log or write a secret value; never read the secrets stored
  with `sbx secret set`: the socket does not expose them, and a program does
  not ask for them.
- `env_name` is recorded with a custom secret, but no such variable is set in
  the environment of a command: the creation request sets it
  (`with_proxied_key()` for a `ProxiedKey`).
- `push_proxied_keys()` replaces the custom secrets of the sandbox: one call
  carries every key.
- Secrets stay through a stop and a start, and go with the sandbox when it is
  deleted. Push only what a sandbox needs.
- In tests, push dummy values only.
- Agent tasks give their agent its keys from the environment, as proxied
  keys, themselves: load the agents skill.
