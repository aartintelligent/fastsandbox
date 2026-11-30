# Sandbox specs

Full page: https://aartintelligent.github.io/fastsandbox/client/blueprint/

A `SandboxSpec` describes a whole sandbox as data, as `docker-sandbox-blueprint`
does: its kit, workspace and mounts, network rules, API keys, MCP servers,
variables and resources. Everything but its name and the values of its keys,
given at launch: one spec serves every sandbox of a job and holds nothing
secret. `spec.launch(...)` applies it in one call and gives a `Lease`.

## API

`SandboxSpec` (immutable; each method returns a new spec, the method of the
crate):

| Member | What it does |
|---|---|
| `SandboxSpec.agent(agent)`, `.base(reference)`, `.package(dir)` | the base kit: an `Agent` (`InvalidKitError` for one `sbx` does not know), a published kit, or a package directory (compiled, or `KitPackage.save`d), which must suit the daemon; the mixins, rules and MCP servers of the spec come after every kit of the package |
| `with_arg(name, value)` | an argument of the base kit |
| `with_mixin(mixin)`, `with_mixin_dir(dir)` | a `Mixin` written in Python, or the mixin of a directory |
| `with_workspace(dir)`, `with_cloned_workspace(repo)`, `with_mount(Workspace(...))` | host paths, absolute; mounts only beside a workspace |
| `with_network_allow(*hosts)`, `with_network_deny(*hosts)` | host patterns, in a generated mixin, from the creation |
| `with_http_allow(hosts, methods, path="/**")`, `with_http_deny(...)` | HTTP rules, applied before the start of the sandbox |
| `with_key(KeySpec)`, `with_agent_keys()`, `with_keys_of(agent)` | API keys written by the proxy; the keys of the agent's profile, each optional (`with_keys_of` for a base kit or a package whose agent the spec does not name) |
| `with_mcp(McpServer)` | an MCP server of claude, copilot or opencode; a token drawn per launch |
| `with_env(key, value)`, `with_cpus(n)`, `with_memory("4g")`, `keep_on_failure()` | variables in clear, resources, keep a failed sandbox |
| `await check(client)` | the rules of a launch and the kit policy of the daemon, nothing pulled: `InvalidSpecError` names the rule and the field (mounts without a workspace among them); `InvalidKitError` for a mixin or MCP server the forge does not take (an agent without an MCP adapter), `KitForgeError` for a kit it refuses |
| `check_keys(keys)` | a value for every key that is not optional, none for a variable no key reads |
| `launch(client, name=None, keys=None, *, cache=None) -> Launch` | awaited, gives the `Lease`; `async with` shuts it down on exit, a failed removal noted on the error of the block and logged, never masking it; a unique name by default; `cache=` a `KitCache`, so the sandboxes of a job forge the kit once |
| `launch_package(client, name=None, keys=None, *, package) -> Launch` | the same, on a `KitPackage` the program holds (in memory or not); the spec names no base kit, `SandboxSpec()`, else `InvalidSpecError` |
| `to_json()`, `SandboxSpec.from_json(form)` | the JSON form of the crate, an unknown field refused |

`KeySpec.for_service(env, service)` (the hosts the kits declare for the
service) or `KeySpec.for_hosts(env, hosts)`; `.optional()`: left out when it has
no value or no kit declares its service, named in `report.keys_left_out`.
`Keys({"ANTHROPIC_API_KEY": value})`, `Keys.from_env(spec)`, `with_key(env,
value)`, `envs`: the values stay in the extension.

`Lease`: `sandbox` (the whole client), `created`, `agent` (`KitAgent`),
`report` (`fastsandbox.models.Report`: `kits`, `network` with its `warning`,
`keys`, `keys_left_out`, `mcp`, `withheld`; never a value), `mcp_token(name)`,
`held`, `await shutdown()` (removes the sandbox by its identifier, its rules and
keys with it), `detach() -> (Sandbox, Session)`. A lease dropped without
either closes its session: the sandbox stops about 30 s later and stays.

## Example

```python
import os

import fastsandbox
from fastsandbox import Agent, Keys, KeySpec, KitCache, SandboxSpec

spec = (
    SandboxSpec.agent(Agent.CLAUDE)
    .with_workspace(os.getcwd())
    .with_network_deny("*.pastebin.com")
    .with_http_allow(["api.github.com"], ["GET"], "/repos/**")
    .with_agent_keys()
    .with_key(KeySpec.for_hosts("ACME_TOKEN", ["api.acme.example"]).optional())
)


async def main() -> None:
    client = await fastsandbox.connect()
    await spec.check(client)
    cache = KitCache()
    for job in ("review-1", "review-2"):
        async with spec.launch(client, job, Keys.from_env(spec), cache=cache) as lease:
            await lease.sandbox.exec(["git", "status"], check=True)
            print(lease.report.kits, lease.report.keys_left_out, lease.report.network.warning)


if __name__ == "__main__":
    fastsandbox.run(main())
```

## Gotchas

- A failure once the sandbox exists raises `LaunchError` (`sandbox`, `id`,
  `step`: `network`, `keys` or `start`, in that order, `kept`), the sandbox removed unless
  `keep_on_failure()`; the daemon error is its `__cause__`.
- A launch, or a `shutdown()`, cancelled on the way still removes its sandbox: the
  crate finishes it in a task of its own, which the interpreter waits for as it
  exits (10 s at most, or until a second Ctrl-C; one cut short is warned of on
  `fastsandbox`).
- An allowance restricts nothing while the global policy allows every host (the
  default policy of `sbx` may, depending on how it was set up): the report
  warns; a refusal is what keeps a sandbox from a host.
- HTTP rules apply before the start: the startup commands get them, the install
  commands, run at the creation, do not.
- MCP servers need the agent named by `SandboxSpec.agent`, or declared by the
  package; not for a published base kit.
