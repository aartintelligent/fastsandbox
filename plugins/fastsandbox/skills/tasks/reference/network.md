# Network rules

Full page: https://aartintelligent.github.io/fastsandbox/framework/network/

## API

`Network` is a frozen value holding the network rules of the sandbox spec of
each run (`allowed`, `denied`, `http_allowed`, `http_denied`), scoped to that
sandbox; `network.apply_to(spec)` gives them to any `SandboxSpec`.

| Constructor | Rule |
|---|---|
| `Network.allow(*hosts)` | allows connections to the hosts, from the creation of the sandbox |
| `Network.deny(*hosts)` | refuses connections to them, whatever else allows them, from the creation |
| `Network.allow_http(*hosts, methods, path="/**")` | allows the HTTP requests of `methods` to the path pattern `path`, from the start of the sandbox |
| `Network.deny_http(*hosts, methods, path="/**")` | refuses them, likewise |
| `a \| b` | combines two values |
| `Network()` | no rule (the default of a task) |

- Hosts are host patterns (`*.githubusercontent.com`, `example.com:443`, a CIDR
  prefix); a URL, a path or a bare `*` raises `InvalidSpecError` when the task
  runs, before anything is created.
- The host rules are a generated mixin of the kit, `/kits/docker-sandbox-network`,
  applied from the creation, install commands included; the HTTP rules come
  before the start, startup commands included, and need `methods`.
- An HTTP rule the daemon refuses makes the run raise `LaunchError`
  (`step="network"`) before the task is called.
- A denied host is answered by the proxy of the sandbox, HTTP 403, in place of
  the host: a request "succeeds" with the status of the proxy.

## Example

```python
from fastsandbox import Context, FastSandbox, Network

PYPI = Network.allow("pypi.org", "files.pythonhosted.org")
GITHUB_GET = Network.allow_http("api.github.com", methods=["GET"])

app = FastSandbox("network")


@app.task(kit="shell", network=PYPI | GITHUB_GET | Network.deny("example.org"))
async def probe(ctx: Context, url: str) -> str:
    """The HTTP status a URL answers from inside the sandbox."""
    output = await ctx.sandbox.exec(
        ["curl", "-sS", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}", url]
    )
    return output.stdout
```

What a run reached, read after the work (inside the task):

```python
from fastsandbox import Context


async def reached_hosts(ctx: Context) -> tuple[list[str], list[str]]:
    log = (await ctx.client.policy.log()).for_sandbox(ctx.sandbox.name)
    return [h.host for h in log.allowed_hosts], [h.host for h in log.blocked_hosts]
```

## Gotchas

- **Rules add to the global policy of the daemon**: what the sandbox reaches
  without them is what that policy allows, every host under the Open preset
  of `sbx`. An allow rule does not confine the sandbox; deny what must stay
  out, and read the activity log (`client.policy.log()`) before the task
  returns.
- Check the baseline, what the global policy decides for a host, with
  `await client.policy.check(NetworkCheck.host("example.org:443"))`
  (`from fastsandbox import NetworkCheck`): the rules of a sandbox are not
  taken into account.
- Two runs, or a run and the rest of the machine, never see each other's
  rules; they go when the sandbox is deleted.
- For an agent task, the hosts of the agent's own service are those its kit
  declares; a refusal covering the host of a key of the agent fails the run
  before anything is created (see the `agents` skill).
- A `Network` is a value: name it once (`PYPI`) and share it between tasks.
