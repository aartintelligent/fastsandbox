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
| `SandboxSpec.agent(agent)`, `.base(reference)`, `.package(dir)` | the base kit: an `Agent`, a published kit, or a package directory (compiled, or `KitPackage.save`d) |
| `with_arg(name, value)` | an argument of the base kit |
| `with_mixin(mixin)`, `with_mixin_dir(dir)` | a `Mixin` written in Python, or the mixin of a directory |
| `with_workspace(dir)`, `with_cloned_workspace(repo)`, `with_mount(Workspace(...))` | host paths, absolute |
| `with_network_allow(*hosts)`, `with_network_deny(*hosts)` | host patterns, in a generated mixin, from the creation |
| `with_http_allow(hosts, methods, path="/**")`, `with_http_deny(...)` | HTTP rules, applied once the sandbox runs |
| `with_key(KeySpec)`, `with_agent_keys()` | API keys written by the proxy; the keys of the agent's profile, each optional |
| `with_mcp(McpServer)` | an MCP server of claude, copilot or opencode; a token drawn per launch |
| `with_env(key, value)`, `with_cpus(n)`, `with_memory("4g")`, `keep_on_failure()` | variables in clear, resources, keep a failed sandbox |
| `await check(client)` | the rules of a launch and the kit policy of the daemon, nothing pulled: `InvalidSpecError` names the rule and the field |
| `check_keys(keys)` | a value for every key that is not optional, none for a variable no key reads |
| `launch(client, name=None, keys=None, *, cache=None) -> Launch` | awaited, gives the `Lease`; `async with` shuts it down on exit; `cache=` a `KitCache` |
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
keys with it), `detach() -> (Sandbox, Session)`.

## Gotchas

- A failure once the sandbox exists raises `LaunchError` (`sandbox`, `id`,
  `step`: `start`, `network` or `keys`, `kept`), the sandbox removed unless
  `keep_on_failure()`; the daemon error is its `__cause__`.
- A launch cancelled on the way still removes its sandbox: the crate finishes it
  in a task of its own.
- An allowance restricts nothing while the global policy allows every host (the
  default): the report warns; a refusal is what keeps a sandbox from a host.
- HTTP rules apply after the start: the install commands run without them.
- MCP servers need the agent named by `SandboxSpec.agent`, or declared by the
  package; not for a published base kit.
