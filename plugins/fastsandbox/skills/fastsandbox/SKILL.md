---
name: fastsandbox
description: Start here for anything about fastsandbox, the Python package of Docker Sandboxes (sbx) - what it is, what it needs on the machine, how its parts fit (the client, FastSandbox tasks, agent tasks, the fake daemon for tests), the rules every program follows, and which skill to load next. Load when a project imports fastsandbox or lists it as a dependency, when the user wants to run code, commands or coding agents in Docker Sandboxes from Python, or asks how to install, set up or use fastsandbox.
---

# fastsandbox

fastsandbox is a Python package (3.12 or newer) for
[Docker Sandboxes](https://docs.docker.com/ai/sandboxes/): a typed async
client of the socket of `sandboxd`, the daemon of Docker Sandboxes, and
FastSandbox, a declarative framework for tasks and coding agents that run in
throw-away sandboxes (microVMs).

**It is a client.** It runs nothing by itself: every call goes through the
socket of the daemon. Docker Sandboxes must be installed and its daemon running
for the current user (`sbx version` answers) before any program works; only
tests can do without it, against the fake daemon. When something fails to
connect, run `/fastsandbox:doctor`.

## Which layer to use

| The user wants to | Use | Load the skill |
|---|---|---|
| Put a coding agent (Claude Code, Codex, Copilot, Cursor, Devin, Docker Agent, Droid, Kiro, OpenCode) to work on a repository | `@app.agent(...)` | `agents` |
| Run a job in a throw-away sandbox: tests, a build, a script, with inputs and a validated result | `@app.task(...)` | `tasks` |
| Drive sandboxes directly: create, run commands, move files, network policy, credentials, images, events, SSH, MCP, daemon settings, kits | `fastsandbox.connect()` and its handles | `client` |
| Describe a whole sandbox as data (kit, mounts, rules, keys, MCP servers) and launch many alike | `SandboxSpec(...).launch(client, ...)` | `client` |
| Test any of the above without a daemon | `fastsandbox.testing.FakeDaemon`, `fake_package` | `testing` |
| Understand an error or a misbehavior | | `troubleshooting` |

A task and an agent task are built on the client: the sandbox of each run is
launched from a `SandboxSpec`, `ctx.sandbox` is a client `Sandbox` and
`ctx.lease` the `Lease` of the launch, so the `client` skill applies inside
tasks too.

**Imports**: every public name comes from `fastsandbox` itself
(`from fastsandbox import FastSandbox, SandboxSpec, Kit, Mixin, McpServer`),
the payloads from `fastsandbox.models`, the errors from
`fastsandbox.exceptions`, the fake daemon from `fastsandbox.testing`. The
modules live in the subpackages `fastsandbox.client`, `fastsandbox.kits`,
`fastsandbox.blueprint` and `fastsandbox.framework`; there is no
`fastsandbox.mixins`, `fastsandbox.agents` or `fastsandbox.applications`.

## Essentials

- **Install order**: Docker Sandboxes, then `uv add fastsandbox` (Python 3.12 or
  newer; `uv python install 3.14` gets one), then `fastsandbox info` to check the
  connection. Kits are forged without the `sbx` CLI on their first use, in
  seconds once the daemon holds the image of the base kit, and kept for the
  next sandboxes; only a kit the CLI alone resolves (a directory or a Git
  repository as the base kit) needs `KitCache(sbx="sbx")`.
- **A sandbox runs while a session is held.** With the client, work inside
  `async with client.create(...) as sandbox, sandbox.running():`; the outer
  block deletes the sandbox, the inner one keeps it running. A task does both
  for you.
- **Everything is async.** From synchronous code: `fastsandbox.run(main())`,
  `fastsandbox.run(task, **inputs)` or `app.run_sync(...)`.
- **The host stays safe by default only if you choose so.** Prefer
  `WorkspaceDir(clone=True)` or `Uploaded(...)` to a read-write
  `WorkspaceDir()`; give unattended code `Network` rules, refusals above all,
  since the default policy of `sbx` may allow every host, and an allowance then
  restricts nothing; read `client.policy.log()` after a run.
- **Results are checked, not trusted.** Run the project's tests in the sandbox
  after an agent; return a validated model, a patch or a file.
- **Secrets**: agent keys are read from the environment of the caller and
  given to the proxy of one sandbox as proxied keys: the sandbox holds a
  placeholder, the proxy writes the key into the requests to its hosts. A
  variable set with `env` is visible inside the sandbox; a secret is a key
  (`KeySpec`, `ProxiedKey`), not a variable. Never print, log, write or
  hard-code a secret; examples and tests use dummy values.
- **Errors** are classes of `fastsandbox.exceptions`, all deriving from
  `SandboxError`; catch the specific one (`NotFoundError`,
  `SandboxTimeoutError`, `CommandFailedError`, `DaemonUnavailableError`...).
- **Real sandboxes cost time and resources.** Ask before running code that
  creates them on the user's daemon; run the tests, which use the fake daemon,
  freely.

## Workflows of this plugin

| Command | What it does |
|---|---|
| `/fastsandbox:new-project` | Scaffolds a project: an agent application, a task application or a client tool, with tests that run without a daemon |
| `/fastsandbox:add-task` | Adds a task or an agent task, and its test, to an existing application |
| `/fastsandbox:doctor` | Checks the machine, read-only: Docker Sandboxes, Python, the package, the API version, the kits, the agent keys |

The `fastsandbox:sandbox-reviewer` agent reviews code that uses fastsandbox
for the mistakes that cost safety or correctness; use it after writing or
changing such code, before running it against the real daemon.

## Documentation

- Site: https://aartintelligent.github.io/fastsandbox/
- Quickstart: https://aartintelligent.github.io/fastsandbox/get-started/quickstart/
- Installation: https://aartintelligent.github.io/fastsandbox/get-started/installation/
- API reference: https://aartintelligent.github.io/fastsandbox/reference/

This plugin is released with the package and carries its version: it
describes that release of fastsandbox.
