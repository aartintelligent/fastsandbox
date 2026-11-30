# Examples

The repository holds one tutorial per file under
[`examples/`](https://github.com/aartintelligent/fastsandbox/tree/main/examples):
each example shows one use of the library from the connection to the cleanup,
every call to the library in plain sight. The examples of the client follow
those of [`docker-sandbox`](https://github.com/aartintelligent/docker-sandbox/tree/main/examples),
under the same names; the parts that are Python alone have their own: kits and
sandbox specs, the fake daemon, and FastSandbox applications. Where the
snippets of this documentation show one thing at a time, an example runs a
whole use end to end, and checks what it does.

## By goal

| To build | Start with | Then read |
|---|---|---|
| A first sandbox | [Quickstart](../get-started/first-steps.md) | [`base`][base], [`shell-exec`][shell-exec] |
| An isolated test runner | [A task on a project](../get-started/first-task.md#a-task-on-a-project) | [`app-tasks`][app-tasks], [`app-host-paths`][app-host-paths] |
| An AI code reviewer | [Stream agent events](../agents/follow.md) | [`app-agent`][app-agent] |
| A patch from a coding agent | [Working with repositories](../agents/repository.md) | [`shell-clone`][shell-clone], [`app-host-paths`][app-host-paths] |
| Agents run concurrently | [Run agents concurrently](../agents/several.md) | |
| A custom environment | [Kits and mixins](../client/kits.md) | [`shell-forge`][shell-forge], [`agent-kit-forge`][agent-kit-forge] |
| A restricted agent runner | [Restrict network access](../agents/network.md), the [security checklist](security.md#a-checklist-for-unattended-agents) | [`shell-network`][shell-network], [`shell-policy`][shell-policy] |
| An application tested without a daemon | [Testing](testing.md) | [`testing-fake-daemon`][testing-fake-daemon] |

## Reading and running an example

From a checkout of the repository:

```sh
just example base
just example shell-exec
just example agent-claude
```

An example reads from top to bottom: its docstring says what it shows, what
was measured on a real daemon, the credentials it reads, and how to run it;
its `main` follows in numbered steps, whose comments say what each call does
and why. Code that several examples need is written in each of them, so that
every example reads on its own. Its entry point is `fastsandbox.run(main())`:
++ctrl+c++ cancels it and the `async with` blocks remove what it created, a
failure ends with its traceback, and a check that does not hold exits with
`error: …`.

Every example but `testing-fake-daemon` talks to the daemon of the current
user, creates the sandboxes it needs and deletes them when it ends: run them
as the user owning the daemon. Kits come from the
[kit cache](../client/kits.md#the-kit-cache) of the client
(`client.package`), which forges them without the `sbx` CLI. The CLI is
needed by `shell-kits`, `kit-cache --compile`, `agent-kit-args`, which
compiles its kit with it, the MCP examples and the `-mcp` variants, which
register MCP servers with it; a terminal by
`shell-interactive` and the interactive agents; a credential by the agents run
unattended. What an example writes on the host stays under
`examples/target/`, which Git ignores. The
[README of the examples](https://github.com/aartintelligent/fastsandbox/blob/main/examples/README.md)
describes each of them in full.

## The basics

| Example | Shows |
|---|---|
| [`base`][base] | Connect, list sandboxes and images, create a sandbox of the `shell` kit, run a command, delete it |
| [`daemon`][daemon] | A client configured before it connects; health, settings, log levels, disk usage, diagnostics; CPU and memory limits and VM metrics |
| [`images`][images] | The images of the daemon: list, pull with progress, inspect, an unknown image |

## Shell sandboxes

| Example | Shows |
|---|---|
| [`shell-lifecycle`][shell-lifecycle] | The life of a sandbox: streamed creation, a failed creation read from its line, typed errors, sessions, start and stop, ports, working directory, guarded deletion |
| [`shell-exec`][shell-exec] | Commands: outputs and exit codes, `check`, users, working directory, environment, deadlines, standard input |
| [`shell-files`][shell-files] | Files, executable scripts, whole directories in both directions, tar archives |
| [`shell-network`][shell-network] | The network policy of one sandbox: denied hosts, HTTP rules, checks, activity log |
| [`shell-policy`][shell-policy] | The global policy: rules added, checked and removed, hosts a rule cannot name refused with their reason (`HostPattern`) and before they are sent, host path permissions, approval prompts |
| [`shell-ports`][shell-ports] | A web server in the sandbox, published on a port of the host |
| [`shell-secrets`][shell-secrets] | Custom secrets, one held as a `SecretStr`, a [proxied key](../client/credentials.md#proxied-keys) and service credentials pushed through the socket, injected by the proxy; the answer of the daemon, and the [credentials it withholds](../client/credentials.md#withheld-credentials) |
| [`shell-ssh`][shell-ssh] | SSH through the socket, with the tunnel of the library relayed to the SSH client of the system |
| [`shell-clone`][shell-clone] | Clone mode: the sandbox works on a private clone, the host fetches its commits |
| [`shell-templates`][shell-templates] | A sandbox saved as an image, started again, exported chunk by chunk and loaded back |
| [`shell-kits`][shell-kits] | A YAML mixin compiled by the `sbx` CLI, added to running sandboxes in place and by a container swap |
| [`shell-forge`][shell-forge] | A package forged without the `sbx` CLI, with a [mixin written in Python](../client/kits.md#mixins-written-in-python) and one read from its directory; kits named as the CLI takes them (`KitRef`); what the forge refuses; the package assembled by hand from its request and its images; the package saved, opened again, and its base kit composed again |
| [`shell-interactive`][shell-interactive] | An interactive shell relayed to the local terminal, resizing included |
| [`shell-events`][shell-events] | The event stream: the replay of recent state, then live events |

## MCP

| Example | Shows |
|---|---|
| [`mcp-gateway`][mcp-gateway] | A local MCP server loaded into the gateway of a sandbox, called from inside |
| [`mcp-remote`][mcp-remote] | A remote server behind a bearer token the gateway injects |
| [`mcp-static`][mcp-static] | A sandbox created with a static set of MCP servers |
| [`mcp-dynamic`][mcp-dynamic] | The tools of the gateway itself: find, add and call a server from inside |

## Coding agents

Three examples per agent `sbx` knows, each a task a program gives an agent,
without a terminal, on one small project, a calculator whose `sub` adds:

- **review**: the agent reviews the code and writes its findings to a file,
  which the program reads back as Python data and checks;
- **`-mcp`**: the agent triages an issue of a tracker served on the host over
  MCP, loaded into the gateway of its sandbox: it reads the issue, finds its
  cause in the code, and comments on the issue through the tool, where the
  program reads the comment;
- **`-automation`**: the agent fixes the bug in a project mounted from the host,
  and the tests decide.

Each runs its agent with
[`AgentRunner.prompt`](../framework/agents.md#one-prompt-unattended), the
command of [`Agent.headless`](../framework/agents.md#one-prompt-unattended),
and gives the key of its agent, read from the environment, to the proxy of its
sandbox alone, as a [proxied key](../client/credentials.md#proxied-keys);
Kiro, whose key `sbx` knows no service for, gets it as is.

| Agent | Review | Issue over MCP | Fix |
|---|---|---|---|
| Claude Code | [`agent-claude`][agent-claude] | [`agent-claude-mcp`][agent-claude-mcp] | [`agent-claude-automation`][agent-claude-automation] |
| Codex | [`agent-codex`][agent-codex] | [`agent-codex-mcp`][agent-codex-mcp] | [`agent-codex-automation`][agent-codex-automation] |
| GitHub Copilot | [`agent-copilot`][agent-copilot] | [`agent-copilot-mcp`][agent-copilot-mcp] | [`agent-copilot-automation`][agent-copilot-automation] |
| Cursor | [`agent-cursor`][agent-cursor] | [`agent-cursor-mcp`][agent-cursor-mcp] | [`agent-cursor-automation`][agent-cursor-automation] |
| Devin | [`agent-devin`][agent-devin] | [`agent-devin-mcp`][agent-devin-mcp] | [`agent-devin-automation`][agent-devin-automation] |
| Docker Agent | [`agent-docker-agent`][agent-docker-agent] | [`agent-docker-agent-mcp`][agent-docker-agent-mcp] | [`agent-docker-agent-automation`][agent-docker-agent-automation] |
| Droid | [`agent-droid`][agent-droid] | [`agent-droid-mcp`][agent-droid-mcp] | [`agent-droid-automation`][agent-droid-automation] |
| Kiro | [`agent-kiro`][agent-kiro] | [`agent-kiro-mcp`][agent-kiro-mcp] | [`agent-kiro-automation`][agent-kiro-automation] |
| OpenCode | [`agent-opencode`][agent-opencode] | [`agent-opencode-mcp`][agent-opencode-mcp] | [`agent-opencode-automation`][agent-opencode-automation] |

[`agent-kit-args`][agent-kit-args] chooses the model and the effort of the
`claude` kit when the `sbx` CLI compiles it (`KitCache(sbx="sbx")`,
`Kit(args=…)`), without starting the agent.
[`agent-kit-forge`][agent-kit-forge] forges the same kit into a directory and
gives Claude Code MCP servers by a mixin
([`Mixin.mcp`](../agents/tools.md)): one of the host, reached from the sandbox
with its own token, a remote one and a stdio one.
[`blueprint`][blueprint] runs the task of the unattended agents from a
[sandbox spec](../client/blueprint.md) launched in one call: the `claude` kit,
the project as workspace and its copy read-only, a tool of the host with the
token the launch draws, a network refusal, the keys of the agent read from the
environment; the work checked without trusting the agent, and the report of
the launch.

## Kits and sandbox specs

| Example | Shows |
|---|---|
| [`kit-cache`][kit-cache] | The [kits](../client/kits.md) end to end: names and checks before any pull, a `KitCache` in memory then in a directory with the pulls of each call counted, a changed mixin, `refresh`, `suits`, packages and mixins saved and opened again, MCP servers of three kinds and `Mixin.mcp`, a sandbox from the cached package, a spec launched on a package held in memory (`launch_package`), and `--compile` with the `sbx` CLI, a mixin then forged over the compiled package (`forge_over`) |
| [`blueprint-json`][blueprint-json] | A [sandbox spec](../client/blueprint.md#from-another-language) written by another program as JSON: refusals that name their rule, `check` and `check_keys`, two sandboxes launched from one spec with one kit cache, each with its own placeholder, the report as JSON, the `to_json` round trip and the keys of an agent for a package (`with_keys_of`) |

## Testing

| Example | Shows |
|---|---|
| [`testing-fake-daemon`][testing-fake-daemon] | A FastSandbox application and client code [tested](testing.md) against `FakeDaemon`, without Docker Sandboxes: `on_exec`, routes, recorded requests and state, `fake_package`, a `PublishedKit` added, the command, the proxied key and the run of an agent task, its agent played by `on_exec`, and what the fake does not do |

## Applications

| Example | Shows |
|---|---|
| [`app-tasks`][app-tasks] | An application and its [tasks](../framework/tasks.md): options as a sandbox spec applies them, inputs and results validated from the signature, `Context` and `Sandbox` injected, a validation error before any sandbox exists, runs at once under `max_concurrency`, a timeout, `async with app:` |
| [`app-host-paths`][app-host-paths] | [Host directories](../framework/host-paths.md) given to tasks: `Uploaded`, `Mounted` read-only, `WorkspaceDir` read-write and `clone=True`, results brought back with `read_text`, `download_dir` and a patch applied on the host |
| [`app-dependencies`][app-dependencies] | A [lifespan](../framework/lifespan.md) and its state, [`Depends`](../framework/dependencies.md) (plain, async, generator, nested, cached per run), the `Context` of a run (`run_id`, logs, progress, `state`, the lease and its report), a synchronous task |
| [`app-agent`][app-agent] | An [agent task](../framework/agents.md): Claude Code on the task project mounted as its workspace, the MCP tools of the examples on the host with the token of each run (`ctx.mcp_token`), its key through the proxy; it runs the agent for real |
| [`app-cli`][app-cli] | The [`fastsandbox` command line](../framework/cli.md) on an application found by its path: `tasks`, `run` with its options, `info` |

[base]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/base.py
[daemon]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/daemon.py
[images]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/images.py
[shell-lifecycle]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_lifecycle.py
[shell-exec]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_exec.py
[shell-files]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_files.py
[shell-network]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_network.py
[shell-policy]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_policy.py
[shell-ports]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_ports.py
[shell-secrets]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_secrets.py
[shell-ssh]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_ssh.py
[shell-clone]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_clone.py
[shell-templates]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_templates.py
[shell-kits]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_kits.py
[shell-forge]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_forge.py
[shell-interactive]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_interactive.py
[shell-events]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/shell_events.py
[mcp-gateway]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/mcp_gateway.py
[mcp-remote]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/mcp_remote.py
[mcp-static]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/mcp_static.py
[mcp-dynamic]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/mcp_dynamic.py
[agent-claude]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_claude.py
[agent-claude-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_claude_mcp.py
[agent-claude-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_claude_automation.py
[agent-codex]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_codex.py
[agent-codex-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_codex_mcp.py
[agent-codex-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_codex_automation.py
[agent-copilot]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_copilot.py
[agent-copilot-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_copilot_mcp.py
[agent-copilot-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_copilot_automation.py
[agent-cursor]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_cursor.py
[agent-cursor-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_cursor_mcp.py
[agent-cursor-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_cursor_automation.py
[agent-devin]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_devin.py
[agent-devin-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_devin_mcp.py
[agent-devin-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_devin_automation.py
[agent-docker-agent]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_docker_agent.py
[agent-docker-agent-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_docker_agent_mcp.py
[agent-docker-agent-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_docker_agent_automation.py
[agent-droid]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_droid.py
[agent-droid-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_droid_mcp.py
[agent-droid-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_droid_automation.py
[agent-kiro]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_kiro.py
[agent-kiro-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_kiro_mcp.py
[agent-kiro-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_kiro_automation.py
[agent-opencode]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_opencode.py
[agent-opencode-mcp]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_opencode_mcp.py
[agent-opencode-automation]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_opencode_automation.py
[agent-kit-args]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_kit_args.py
[agent-kit-forge]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/agent_kit_forge.py
[blueprint]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/blueprint.py
[kit-cache]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/kit_cache.py
[blueprint-json]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/blueprint_json.py
[testing-fake-daemon]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/testing_fake_daemon.py
[app-tasks]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/app_tasks.py
[app-host-paths]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/app_host_paths.py
[app-dependencies]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/app_dependencies.py
[app-agent]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/app_agent.py
[app-cli]: https://github.com/aartintelligent/fastsandbox/blob/main/examples/app_cli.py
