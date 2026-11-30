---
name: troubleshooting
description: Diagnosing and fixing fastsandbox programs that fail or misbehave - the daemon of Docker Sandboxes unreachable or of an unsupported version, kits slow or failing to forge or compile, agent credentials and network, HTTP 403 from the proxy, timeouts, failed commands, validation errors, files of the host changed or work lost, sandboxes that stop, tests answered 501 by the fake daemon, and how to look inside a kept sandbox. Load when an error of fastsandbox (DaemonUnavailableError, UnsupportedVersionError, TaskError, SandboxTimeoutError, CommandFailedError…) or an unexpected behavior shows up.
---

# Troubleshooting

Every error of fastsandbox derives from `SandboxError`, with a `message`, the
`operation` that failed when known, and `transient` (whether the same call may
succeed later). The command line prints it as `fastsandbox: <message>` and
exits with 1. Start every diagnosis with:

```sh
sbx version          # Docker Sandboxes installed, its daemon answering
fastsandbox info     # the socket fastsandbox found, sbx and API versions, kit cache
fastsandbox -v run app.py TASK --input-name value   # what fastsandbox does, logged
```

Full documentation: https://aartintelligent.github.io/fastsandbox/guides/troubleshooting/

## Reaching the daemon

| Symptom | Cause | Fix |
|---|---|---|
| `DaemonUnavailableError` (a `ConnectionError`, `path` = the socket tried) | Docker Sandboxes is not installed, its daemon does not run for this user, or the socket is elsewhere | Install Docker Sandboxes (https://aartintelligent.github.io/fastsandbox/get-started/installation/), check `sbx version` as the same user; `DOCKER_SANDBOXES_API` names another socket |
| `UnsupportedVersionError` (`found`, `supported`) | the daemon runs an API version this release was not checked against | upgrade fastsandbox; to go on at your own risk, `client = await fastsandbox.connect(version_policy="warn")` and `FastSandbox(client=client)` |
| warning `the deletion of sandbox … failed` / `the removal of sandbox … failed` (logger `fastsandbox` or `fastsandbox.task.<name>`) | the daemon could not remove the sandbox at the end of a block or a run; the error of the block, if any, went on with the failure in its `__notes__` | remove the sandbox named: `sbx rm NAME` or `await client.sandbox(NAME).delete(force=True)` |
| warning on a `fastsandbox.native.<crate>.<module>` logger, such as `a lease was dropped without shutdown … sandbox="job-1"` | a crate of `docker-sandbox` says what it could not do: a lease never shut down, a session the daemon closed, a sandbox it could not delete | shut leases down (`async with spec.launch(...)`), remove the sandbox named; `logging.getLogger("fastsandbox.native").setLevel(logging.DEBUG)` before connecting logs each request to the daemon |
| the first run of a kit waits for minutes | the daemon pulls the image of the base kit, once; or a cache given the `sbx` CLI compiles the kit | wait for the pull, which later runs skip; compile a kit only the CLI resolves ahead of time, `fastsandbox kits compile <kit>` |
| `KitForgeError` | the base kit is one only the `sbx` CLI builds (a directory, a Git repository), or the kit policy of the daemon forbids forging | give the cache the CLI, `KitCache(sbx="sbx")`, or take a published kit |
| `InvalidKitError` (`kit`, `reason`) | a kit not named as `sbx create` names one (a name without a slash that is not an agent, a mixin naming no directory), a mixin only the CLI resolves (an image, a Git repository), or the forge refuses a kit argument, its value, or a mixin descriptor; a `Mixin` written in Python, `Mixin.mcp()` included, is checked as it is made | read `reason`: how the CLI names kits, the values and pattern the kit declares, or what a mixin may not declare; a mixin only the CLI resolves needs `KitCache(sbx="sbx")`, a mixin forges once its `spec.yaml` is in the JSON subset of YAML, or written in Python (`Mixin`) |
| `KitCompileError` | the `sbx` CLI, given to the cache, could not compile the kit, or is not on `PATH` | install the `sbx` CLI with Docker Sandboxes; run the compile by hand to see its output |
| `KitPackageError` (`path`) | a kit package directory is missing or invalid | delete it from the kit cache (`fastsandbox info` prints where) and make it again |
| a kit of a registry or a Git repository is out of date | the cache reuses a package while it suits the daemon (`KitPackage.suits`), and does not see a base kit that moved | `await client.kits.refresh(client, kit)` makes it again; a mixin whose `spec.yaml` changed is made again by itself |

## Declaring and running tasks

| Symptom | Cause | Fix |
|---|---|---|
| `pydantic.ValidationError` before anything runs, or `fastsandbox: invalid inputs of task …` (exit status 2) from the command line | the inputs do not match the signature (missing, wrong type, unknown name: extra inputs are refused) | the message names the field; on the command line, the option, `--name-with-dashes` |
| `pydantic.ValidationError` after the run | the result does not match the return annotation | fix the annotation or the returned value; the sandbox is already deleted |
| `TaskError` when declaring | `*args`/`**kwargs`, two tasks of the same name, an unknown agent or `shell` (which runs no prompt), an unreadable `timeout` (`ValueError`) | one task per name; agents are `claude`, `codex`, `copilot`, `cursor`, `devin`, `docker-agent`, `droid`, `kiro`, `opencode`; durations like `"90s"`, `"10m"`, `"1h30m"` |
| `TaskError` when running | unknown task name, two `WorkspaceDir` inputs, a dependency with a plain parameter, an agent kit that describes no agent, `ctx.mcp_token(name)` for a server of the host the task does not register, `async with app:` entered twice | the message says which |
| `SandboxTimeoutError` (`after`) | the function went over the `timeout` of the task, or a command or `prompt` over its own | raise the deadline; stream or log the work to see where the time goes |
| `CommandFailedError` (`exit_code`, `stdout`, `stderr`) | a command run with `check=True` exited non-zero | read its output from the error |
| `InvalidSpecError` (raised before anything is created) | a network rule of the task names no host pattern, an HTTP rule names no method, a refusal covers the host of a key or of an MCP server, a variable is set twice, or a `Mounted` input has no `WorkspaceDir` beside it (`mounts`: the daemon mounts further directories only beside a workspace) | write host patterns (`*.example.com`, not a URL), give `methods`, narrow the refusal; give a task that mounts data a `WorkspaceDir` too, or `Uploaded`; with the client, a bad host raises `InvalidRequestError` instead |
| `LaunchError` (`sandbox`, `id`, `step`, `kept`) | the sandbox of the run was created, then failed to take its HTTP rules (`network`) or its keys (`keys`), or to start (`start`, its startup commands included); it is removed unless `kept`, as with `keep=True` | read its `__cause__`, the error of the daemon; a kept sandbox is removed by its `id` |
| `RuntimeError: asyncio.run() cannot be called from a running event loop` | `app.run_sync` or `fastsandbox.run` called from async code | `await app.run(...)` there |
| `fastsandbox run` says no application found | no `APP` given and no `app.py`, `main.py` or `[tool.fastsandbox] app` | pass `path/to/file.py[:name]` or set `[tool.fastsandbox] app` |

## Agents and the network

| Symptom | Cause | Fix |
|---|---|---|
| the agent fails to authenticate | its key is not in the environment of the process that runs the task, so none was given; or no kit of the sandbox declares its service, so it was left out (`ctx.lease.report.keys_left_out`) | export it in the shell that runs `fastsandbox run` (`ANTHROPIC_API_KEY` for `claude`, see the `agents` skill); without one, a secret stored with `sbx secret set` applies |
| the run logs `the daemon withholds the credentials …` | the daemon does not authorize the credential the kit declares: its proxy injects nothing for it | export the key of the agent, which goes to the proxy whatever the daemon authorizes; `ctx.lease.report.withheld` names the services |
| the agent cannot reach its service | the task or the global policy refuses a host the agent needs | a refusal that covers the host of a key fails the run before anything is created (`InvalidSpecError`); read the activity log for the others |
| a host answers HTTP 403 | a rule denies it: the proxy of the sandbox answers in place of the host | read the activity log, `(await client.policy.log()).for_sandbox(name)`, and allow the host if it is needed |
| the agent does not get the tools of a server of the host | the server of `mcp=[McpServer.host(name, port)]` does not serve streamable HTTP at `/mcp` on that port of the loopback, or refuses the token of the run | serve on `127.0.0.1:<port>/mcp` and accept the bearer token `ctx.mcp_token(name)` gives, drawn for each run (`lease.mcp_token(name)` with a spec, `env=server.env(token)` for a sandbox created by hand); the configuration of the agent in the sandbox shows the registration, `~/.claude.json` for `claude` |
| `InvalidKitError` for an MCP server (`Mixin.mcp`, `McpServer.to_json`, a task given `mcp=`) | an agent other than `claude`, `copilot`, `opencode`; two servers of one name; a stdio server given a token; a server reached at a URL given arguments; a URL that is not http(s) | build servers with `McpServer.host()`, `remote()` or `stdio()`, never `McpServer(name=..., url=...)` |
| a host you did not allow is reached | rules add to the policy of the daemon, which may allow every host, depending on how `sbx` was set up: an allowance then restricts nothing (the report of a launch says so, `report.network.warning`, and a run logs it as a warning on `fastsandbox.task.<name>`) | deny what must stay out (`Network.deny`); check with `client.policy.check(...)` |

## Where the work went

| Symptom | Cause | Fix |
|---|---|---|
| files of the host repository changed | `WorkspaceDir()` and read-write `Mounted` are live mounts | use `WorkspaceDir(clone=True)`, `Uploaded` or `Mounted(..., read_only=True)`, and return the work (a patch, a file) |
| the work done in the sandbox is gone | a clone and an upload go with the sandbox, deleted after the run | return what you keep from the task, or `download_dir` it; `keep=True` to inspect |
| a sandbox created with the client stops | the daemon stops a sandbox about 30 seconds after its last session | work in it inside `async with sandbox.running():` |
| `ConflictError` on create | a sandbox of that name exists | another name (`fastsandbox.unique_name("job")`), or delete the old one |

## Tests

| Symptom | Cause | Fix |
|---|---|---|
| HTTP 501 from the fake daemon | SSH tunnels are not faked by `FakeDaemon` (attached commands and agent runs are, through `on_exec`) | test the code that opens the tunnel against the real daemon (see the `testing` skill) |
| a test cannot forge a kit (`pull access denied`) | the fake daemon serves only the published `shell` and `claude` kits | add the kit to `daemon.kits` as a `PublishedKit`, or pass the package itself, `kit=fake_package(...)` |
| `NotFoundError` (404) in a test | a route the fake does not serve | add it with `@daemon.route(method, pattern)` returning a `Response` |

## Looking inside a sandbox

Keep the sandbox of a run and open a shell in it:

```python
from fastsandbox import Context, FastSandbox

app = FastSandbox("debug")


@app.task(kit="shell", keep=True)
async def investigate(ctx: Context) -> str:
    ctx.log(f"kept sandbox: {ctx.sandbox.name}")
    output = await ctx.sandbox.exec("ls -la /tmp")
    return output.stdout
```

```sh
sbx ls                                                       # find the kept sandbox
ssh -o ProxyCommand="fastsandbox ssh-proxy NAME" agent@NAME  # a shell in it, through the socket
```

From Python, `client.sandbox(NAME)` reaches it (`exec`, `read_text`,
`network_rules()`…). It stops once nothing holds a session; delete it when you
are done, with `sbx` or `await client.sandbox(NAME).delete()`. Remove
`keep=True` afterwards.

To report a bug: the output of `fastsandbox info` and the smallest task that
shows it, at https://github.com/aartintelligent/fastsandbox/issues (never paste
secret values).
