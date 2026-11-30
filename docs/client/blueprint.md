# Sandbox specs

A [`SandboxSpec`][fastsandbox.SandboxSpec] describes a whole sandbox as data:
its kit, its workspace and mounts, its network rules, the API keys its proxy
writes for it, the MCP servers of its agent, its variables and its resources.
Everything but its name and the values of its keys, which come at launch, so
that one spec serves every sandbox of a job and holds nothing secret.
[`launch()`][fastsandbox.SandboxSpec.launch] applies it in one call and gives
a [`Lease`][fastsandbox.Lease], which owns the sandbox until it is shut down.

The spec is the one of `docker-sandbox-blueprint`: each method below is a
method of the crate, its rules are those of the crate, and its JSON form is
the one a program in another language hands the crate. FastSandbox launches
the sandbox of each run of a task this way.

```python title="docs_src/client/blueprint.py" hl_lines="7-13 18 22"
--8<-- "docs_src/client/blueprint.py"
```

## Writing a spec

A spec starts from its base kit, then each method returns a new spec:

| Method | What the sandbox gets |
|---|---|
| `SandboxSpec.agent(agent)` | the kit of an [`Agent`][fastsandbox.Agent], resolved as `sbx create <agent>` resolves it |
| `SandboxSpec.base(reference)` | a published kit, `docker.io/sbx/shell:latest` |
| `SandboxSpec()` | no base kit: the sandbox is launched on a package the program holds (see [Launching on a package](#launching-on-a-package)) |
| `SandboxSpec.package(dir)` | the kit package of a directory, compiled by the CLI or saved ([`KitPackage.save`][fastsandbox.KitPackage.save]), which must suit the daemon; the mixins, network rules and MCP servers of the spec are composed after every kit of the package, its own mixins included |
| `with_arg(name, value)` | an argument of the base kit, `model` for `claude` |
| `with_mixin(mixin)`, `with_mixin_dir(dir)` | a [mixin written in Python](kits.md#mixins-written-in-python), or the mixin of a directory |
| `with_workspace(dir)`, `with_cloned_workspace(repository)` | a host directory as its workspace, or a private clone of a Git repository |
| `with_mount(Workspace(...))` | a further host directory or file, beside a workspace |
| `with_network_allow(*hosts)`, `with_network_deny(*hosts)` | host rules, from its creation |
| `with_http_allow(hosts, methods, path)`, `with_http_deny(...)` | HTTP rules, from its start |
| `with_key(KeySpec.for_service(...))`, `with_agent_keys()`, `with_keys_of(agent)` | API keys the proxy writes for it |
| `with_mcp(server)` | an [MCP server](../agents/tools.md) registered in its agent |
| `with_env(key, value)` | a variable, in clear: a secret is a key |
| `with_cpus(n)`, `with_memory("4g")` | its resources |
| `keep_on_failure()` | a failed launch keeps the sandbox, for a look inside |

[`check(client)`][fastsandbox.SandboxSpec.check] checks a spec against the
rules of a launch and the kit policy of the daemon, without pulling or writing
anything but reading its mixin directories.
[`InvalidSpecError`][fastsandbox.exceptions.InvalidSpecError], a `ValueError`,
names the rule a spec breaks and its field: two base kits or none, a host that
is not a host pattern, a refusal that covers the host of a key or of an MCP
server (a refusal wins over any allowance), a variable set twice, a relative
path, further mounts without a workspace (the daemon refuses them, and a
workspace is read-write). A mixin or an MCP server the forge does not take, MCP servers for an
agent other than `claude`, `copilot` or `opencode` for instance, raises
[`InvalidKitError`][fastsandbox.exceptions.InvalidKitError], and a kit the
forge refuses [`KitForgeError`][fastsandbox.exceptions.KitForgeError]. A
launch makes the same checks first.

## Keys

A [`KeySpec`][fastsandbox.KeySpec] names the variable an agent reads a key
from and the hosts the proxy writes the key for:
[`KeySpec.for_service(env, service)`][fastsandbox.KeySpec.for_service], the
hosts the kits of the sandbox declare for a service (`anthropic` for the
`claude` kit), or
[`KeySpec.for_hosts(env, hosts)`][fastsandbox.KeySpec.for_hosts]. It becomes a
[`ProxiedKey`](credentials.md#proxied-keys): the sandbox holds a placeholder,
and the key only travels over the socket, to the daemon.

- [`Keys`][fastsandbox.Keys] gives the values at launch, by variable.
  [`Keys.from_env(spec)`][fastsandbox.Keys.from_env] reads them from the
  environment of the process; the values stay in the native extension, and no
  method reads one back.
- [`check_keys(keys)`][fastsandbox.SandboxSpec.check_keys] checks that every
  key has a value, and that no value is given for a variable no key reads,
  most likely a misspelt one.
- An [optional key][fastsandbox.KeySpec.optional] may have no value, and one
  of a service no kit declares is left out rather than refused: the report of
  the launch names it, in `keys_left_out`.
- [`with_agent_keys()`][fastsandbox.SandboxSpec.with_agent_keys] gives the
  sandbox every key its agent takes, as its profile says
  ([`Agent.keys`][fastsandbox.Agent.keys]), each optional: whichever the
  environment holds goes to the proxy. It gives nothing for a published base
  kit or a package, whose agent is known once its kit is forged:
  [`with_keys_of(agent)`][fastsandbox.SandboxSpec.with_keys_of] gives the keys
  of the agent given, whatever the base kit, for a package compiled for that
  agent for instance.

## Launching

[`spec.launch(client, name, keys)`][fastsandbox.SandboxSpec.launch] returns a
[`Launch`][fastsandbox.Launch], used as [`client.create()`](sandboxes.md) is:
awaited, it gives the [`Lease`][fastsandbox.Lease]; as an async context
manager, it shuts the lease down on the way out, also on an error or a
cancellation, without masking the error of the block, as
[`client.create()`](sandboxes.md#creating-a-sandbox) does: a removal that
fails too is noted on it and logged. The steps, those of the crate:

1. check the spec and the values of its keys;
2. forge its kit in memory, or take it from a [`KitCache`](kits.md#the-kit-cache)
   given as `cache=`: the sandboxes of a job then forge it once;
3. draw a token for each MCP server of the host, and prepare the keys;
4. create the sandbox;
5. start it, apply its HTTP rules and push its keys;
6. return the lease, which holds its session.

The lease gives the sandbox ([`lease.sandbox`][fastsandbox.Lease.sandbox],
with the whole client), the answer of its creation
([`created`][fastsandbox.Lease.created]), the agent its kit declares
([`agent`][fastsandbox.Lease.agent]), the token of each MCP server of the host
([`mcp_token(name)`][fastsandbox.Lease.mcp_token]), for the server to check in
the requests of that sandbox alone, and the report.
[`shutdown()`][fastsandbox.Lease.shutdown] removes the sandbox, its network
rules and its keys with it, by its identifier: never another sandbox given
the same name since; a shutdown given up on the way, by a timeout or Ctrl-C,
still removes it, in a task of the crate that the exit waits for too, and a
removal that fails then is logged by `docker-sandbox`.
[`detach()`][fastsandbox.Lease.detach] gives the sandbox
and its session to the program instead, which removes it;
[`held`][fastsandbox.Lease.held] says whether the lease still owns the
sandbox. A lease dropped without either closes its session: the sandbox stops
about 30 seconds later and stays, until it is removed.

A launch that fails once the sandbox exists removes it and raises
[`LaunchError`][fastsandbox.exceptions.LaunchError], which names the sandbox,
its identifier, the step that failed (`network`, `keys`, `start`, in the order
of the launch) and whether
the sandbox stays (`kept`); the error of the daemon is its `__cause__`. A
launch abandoned on the way, by a timeout or Ctrl-C, still removes the sandbox
it created: the crate finishes it in a task of its own, which the interpreter
waits for as it exits, for 10 s at most or until a second Ctrl-C.

### Launching on a package

A program that holds a [kit package](kits.md#packages), forged once in memory
or compiled, launches its sandboxes on it with
[`spec.launch_package(client, name, keys, package=package)`][fastsandbox.SandboxSpec.launch_package],
nothing written to a directory of its own. The spec names no base kit,
`SandboxSpec()`, and the rules of `SandboxSpec.package` apply: the package
suits the daemon, takes no kit arguments, and is launched as it is, or under
the mixins, network rules and MCP servers of the spec, its own kits kept.
A spec that names a base kit of its own is refused with `InvalidSpecError`,
and `check` and `launch` refuse a spec without one. The JSON form of a spec
has no such base kit: a package in memory is a value of the program.

```python
shell = await KitForge(client).forge("shell")
spec = SandboxSpec().with_network_deny("*.pastebin.com")
for job in ("job-1", "job-2"):
    async with spec.launch_package(client, job, package=shell) as lease:
        await lease.sandbox.exec(["make", "test"])
```

## The report

[`lease.report`][fastsandbox.Lease.report] is a
[`Report`][fastsandbox.models.Report] of what the launch did, which never
holds the value of a key or of a token:

- `kits`: the kits of the sandbox, the mixins the spec generates included,
  `/kits/docker-sandbox-network` for its host rules and
  `/kits/docker-sandbox-mcp-<agent>` for its MCP servers;
- `network`: its rules, with a `warning` when the global policy of the daemon
  allows every host, as the default policy of `sbx` may, depending on how it
  was set up, so that the allowances of the spec restrict nothing;
- `keys`, where each key goes, and `keys_left_out`, with the reason;
- `mcp`, the servers registered in the agent;
- `withheld`, the services whose credential the daemon withholds.

## Network rules

The host rules of a spec are a mixin of its kit: the daemon creates them with
the sandbox, applies them from its creation, and removes them with it. The
HTTP rules, on methods and paths, are applied before the sandbox starts, scoped
to it: they cover its startup commands, not its install commands. Both add to the
global policy of the daemon: see the [network model](../concepts/network.md). Every host is a
host pattern, `api.example.com`, `*.example.com` or `example.com:8443`; a URL
or a path raises [`InvalidSpecError`][fastsandbox.exceptions.InvalidSpecError]
before anything is created, since the daemon would store it and never apply
it. An HTTP rule the daemon refuses fails the launch at its `network` step,
with [`LaunchError`][fastsandbox.exceptions.LaunchError]. The rules of a sandbox
handle, by contrast, apply to a sandbox that runs already (see
[Network and policy](network.md)).

## From another language

[`to_json()`][fastsandbox.SandboxSpec.to_json] and
[`SandboxSpec.from_json()`][fastsandbox.SandboxSpec.from_json] are the JSON
form of the crate, the same fields, an unknown one refused with
[`InvalidSpecError`][fastsandbox.exceptions.InvalidSpecError]: a program in
another language writes a spec, and a Python one launches it.

```json title="docs_src/client/blueprint_spec.json"
--8<-- "docs_src/client/blueprint_spec.json"
```

```python title="docs_src/client/blueprint_json.py" hl_lines="12 14"
--8<-- "docs_src/client/blueprint_json.py"
```
