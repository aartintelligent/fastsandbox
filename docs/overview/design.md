# Design

fastsandbox is a Python package over a Rust library. This page records the
layers and the decisions that shape them, each in a few sentences, with a link
to the page that shows it in use.

## Layers

```mermaid
flowchart LR
    app["Your program<br/>FastSandbox tasks and agents"] --> python["fastsandbox.client, .kits, .blueprint<br/>(Python)"]
    python --> native["fastsandbox._native<br/>(PyO3)"]
    native --> crate["docker-sandbox, -kit, -blueprint<br/>(Rust)"]
    crate -- "Unix socket" --> daemon["sandboxd<br/>(sbx daemon)"]
    daemon --> sandboxes["Sandboxes<br/>(microVMs)"]
```

The package is laid out by the crate it binds: `fastsandbox.client` binds
`docker-sandbox`, the client of the socket; `fastsandbox.kits` binds
`docker-sandbox-kit`, the kits and the agents `sbx` knows;
`fastsandbox.blueprint` binds `docker-sandbox-blueprint`, the sandbox specs;
`fastsandbox.framework`, FastSandbox, is Python alone. The names a program
uses most are imported from `fastsandbox` itself; the others from the
subpackage that holds them: the payloads from `fastsandbox.models`
(`HostPattern`), the errors from `fastsandbox.exceptions` (`KitForgeError`),
the fake daemon from `fastsandbox.testing` (`FakeDaemon`), and the
capabilities of a mixin written in Python from `fastsandbox.kits`
(`NetworkCapability`). The framework is written on the public API
of the other three: each run is launched from a sandbox spec. They validate
every payload with the models of `fastsandbox.models` and raise the errors of
`fastsandbox.exceptions`; the native extension only bridges the Rust
libraries: handles, awaitables on a shared tokio runtime, streams and errors.

## Decisions

**One source of truth for the daemon.** Every route, field and behavior of the
daemon comes from `docker-sandbox`, which audits the socket API version by
version, and so do the rules of its kits and of a launch. A new route goes
into the crates first, then here; the package never talks to the socket on its
own, and never works around what the crates do not do yet.

**A bridge without logic.** The native extension has one frozen class per
handle of the crate and turns every async method into an awaitable. Helpers,
defaults and conveniences are Python, where they can be read, typed and
tested.

**Payloads in the shape of the crate.** The models use the field names of the
crate, accept the daemon's own names as aliases, and keep the fields they do not
know, so that a newer daemon loses nothing on the way.
See the [models](../reference/models.md).

**Errors classified once.** The extension raises the classes of
`fastsandbox.exceptions`, built by name from the errors of the crate, with
their details as typed attributes; a program catches `NotFoundError` or
`SandboxTimeoutError` without importing the extension or reading a message.
See [Errors](../client/errors.md).

**The API version is checked.** The socket API is private and changes with
`sbx` releases. `connect()` compares the API version of the daemon with the
range this release was checked against, and refuses one outside it unless told
otherwise. See [The API version](../client/index.md#the-api-version).

**A sandbox runs while a session is held.** The daemon stops a sandbox about
30 seconds after its last session closes, so code that works in one does it inside
`async with sandbox.running()`, and a task holds a session for its whole run.
See [Sessions](../client/sandboxes.md#sessions).

**Kits forged without the CLI.** The daemon cannot resolve a kit by itself: a
kit package holds what the `sbx` CLI would send for a kit, and every sandbox of
that kit is created from it through the socket alone. fastsandbox reads kits as
the CLI reads them, forges the package itself, the base kit rebuilt from its
published image, and keeps it, in memory or in a directory, for as long as it
suits the daemon; a mixin changed is made again. The CLI compiles only the kits
that it alone resolves, when asked. See [Kits](../client/kits.md).

**A sandbox described as data.** Everything a sandbox receives but its name and
the values of its keys is a sandbox spec, which the crate checks and launches
in one call: the kit, the mounts, the network rules, the keys, the MCP servers.
The rules of a launch are those of the crate alone, and its JSON form serves a
program in another language. See [Sandbox specs](../client/blueprint.md).

**The task runs on the host.** The function of a task runs in the process of
its caller; what runs in the sandbox is what it asks the sandbox to run. Its
sandbox is launched from the spec its task and its inputs describe before the
call, and removed after it, whatever happened.
See [What a run does](../framework/index.md#what-a-run-does).

**Keys given, never read.** The socket never reads the secrets stored with
`sbx secret set`. The keys of an agent are read from the environment of the
host and given to the proxy of the sandbox of the run only, which writes them
in place of a placeholder; their values stay in the native extension and never
come back to Python. See [Agents](../framework/agents.md#keys).
