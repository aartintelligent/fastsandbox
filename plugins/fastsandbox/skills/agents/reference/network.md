# The network of an agent

Full page: https://aartintelligent.github.io/fastsandbox/agents/network/

Every connection of a sandbox goes through a proxy that applies the daemon's
network policy. A task's `network` rules are added for its sandbox alone and go
with it.

## API

| Rule | Effect |
|---|---|
| `Network.allow(*hosts)` | Allows connections to the host patterns, from the creation of the sandbox |
| `Network.deny(*hosts)` | Refuses connections to them, whatever else allows them |
| `Network.allow_http(*hosts, methods, path="/**")` | Allows the HTTP requests of `methods` to the path pattern, from the start of the sandbox |
| `Network.deny_http(*hosts, methods, path="/**")` | Refuses them, likewise |

`|` combines rules; a `Network` is a value that tasks can share. The host rules
are a mixin of the kit, applied from the creation of the sandbox; the hosts the
agent's kit declares (`api.anthropic.com` for Claude Code) are allowed as the
kit says. A refusal that covers the host a key of the agent goes to fails the
run before anything is created (`InvalidSpecError`). Without `network`, no rule
is added.

After the run: `(await ctx.client.policy.log()).for_sandbox(ctx.sandbox.name)`
is a `NetworkLog` with `allowed_hosts` and `blocked_hosts`, each a list of
`HostActivity` (`host` as `host:port`, `count_since`, `rule`, `reason`, ...).
Before relying on a rule, `await client.policy.check(NetworkCheck.host("example.org:443"))`
says what the policy decides and which rule decides it.

## Example

```python
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel

from fastsandbox import Context, FastSandbox, Network, WorkspaceDir

app = FastSandbox("upgrades")

# What the agent needs besides its own service.
NEEDS = Network.allow("pypi.org", "files.pythonhosted.org") | Network.allow_http(
    "api.github.com", methods=["GET"]
)


class Outcome(BaseModel):
    ok: bool
    reached: list[str]
    refused: list[str]


@app.agent("claude", network=NEEDS | Network.deny("example.org"), timeout="20m")
async def upgrade(
    ctx: Context, repo: Annotated[Path, WorkspaceDir(clone=True)], package: str
) -> Outcome:
    """Has Claude Code upgrade a dependency, then reports what the sandbox reached."""
    run = await ctx.agent.prompt(
        f"Upgrade {package} to its latest version and fix what breaks.",
        working_dir=str(repo.resolve()),
    )
    log = (await ctx.client.policy.log()).for_sandbox(ctx.sandbox.name)
    return Outcome(
        ok=run.ok,
        reached=[host.host for host in log.allowed_hosts],
        refused=[host.host for host in log.blocked_hosts],
    )
```

## Gotchas

- Rules **add** to the daemon's policy, and the default policy of `sbx` may
  allow everything: an allow rule does not block the rest, a deny rule does
  block its host. Check the baseline with `client.policy.check(...)`.
- A refused host is answered by the proxy with HTTP 403, in place of the host:
  the agent sees a 403, not a connection error.
- An HTTP rule the daemon refuses makes the run raise `LaunchError`
  (`step="network"`) before the task is called.
- The default policy of `sbx` may allow every host, depending on how it was set
  up: an allowance then restricts nothing until its global policy does; a refusal is what keeps the agent from a host.
- Rules are scoped to the run's sandbox: never add global rules
  (`client.policy.apply` without `for_sandbox`) from a task.
