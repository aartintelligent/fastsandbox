# Reference

The reference of every public name of `fastsandbox`, rendered from the
docstrings and the annotations of the package. Names are given as they are
imported: `fastsandbox.Sandbox`, not the module that defines it. The payloads
are in [`fastsandbox.models`](models.md), the errors in
[`fastsandbox.exceptions`](exceptions.md), the fake daemon in
[`fastsandbox.testing`](testing.md), and the capabilities of a mixin in
`fastsandbox.kits`.

| Page | Holds |
|---|---|
| [Client](client.md) | `connect()`, `Client`, `Creation`, `ProxiedKey`, the socket and the API version |
| [Sandboxes](sandboxes.md) | `Sandboxes`, the collection, and `Sandbox`, the handle of one sandbox |
| [Sessions and streams](sessions.md) | `Session`, `Interactive`, `Stream`, `SshTunnel` |
| [Daemon services](services.md) | `Daemon`, `Images`, `Policy`, `Mcp`, `Events`, `Prompts` |
| [Sandbox specs](blueprint.md) | `SandboxSpec`, `KeySpec`, `Keys`, `Launch`, `Lease` |
| [Kits](kits.md) | `Kit`, `KitRef`, `KitPackage`, `KitAgent`, `KitForge`, `KitCompiler`, `KitCache`; mixins written in Python: `Mixin`, `KitDescriptor`, `LifecycleStep`, and the capabilities of `fastsandbox.kits`, `LifecycleCapability`, `LifecycleConfig`, `NetworkCapability`, `NetworkConfig`, `NetworkRules`; the MCP servers of an agent, `McpServer` |
| [FastSandbox](applications.md) | `FastSandbox`, `run()`, `Task`, `Context`, `unique_name()` |
| [Agents](agents.md) | `Agent`, `AgentKey`, `Headless`, `AgentRunner`, `AgentRun` |
| [Parameters](params.md) | `Depends`, `WorkspaceDir`, `Mounted`, `Uploaded`, `Network` and its `HttpRule` |
| [Models](models.md) | the Pydantic models of the daemon API |
| [Exceptions](exceptions.md) | `SandboxError` and the errors derived from it; a misuse of the API raises a built-in exception instead, `RuntimeError` for a handle used once closed, `ValueError` or `IndexError` for an invalid argument (see [Outside the hierarchy](../client/errors.md#outside-the-hierarchy)) |
| [Types](types.md) | `Command`, `VersionPolicy`, `Lifespan`, `ProgressHandler` |
| [Testing](testing.md) | `FakeDaemon`, its `Request` and `Response`, `PublishedKit`, `fake_package()` |
