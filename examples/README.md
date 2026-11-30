# Examples

One tutorial per file: each example shows one use of fastsandbox, from the
connection to the cleanup, with every call to the library written in the
file itself. The examples of the client follow those of
[`docker-sandbox`](https://github.com/aartintelligent/docker-sandbox/tree/main/examples),
under the same names, written against the Python API, but for the agents:
those of `docker-sandbox` open the session of the agent in the terminal, these
give the agent a task without one, as a program does. The parts that are
Python alone have their own: [`kit-cache`](#kits-and-sandbox-specs),
[`blueprint-json`](#kits-and-sandbox-specs), `testing-*` for
[the fake daemon](#testing-without-docker-sandboxes) and `app-*` for
[FastSandbox applications](#applications). Run one from the repository root:

```sh
just example base
just example agent-claude
# or
uv run python examples/shell_exec.py
```

## Reading an example

An example reads from top to bottom. Its module docstring says what it shows,
what was measured on a real daemon, the credentials it reads, and the command
that runs it. Its `main` follows in numbered steps, whose comments say what
each call does and why. Code that several examples need is written in each of
them, so that every example reads on its own: the agent examples make the same
calls, one file per agent. [`common/`](#common) holds only what is not a use
of the library.

The entry point is `fastsandbox.run(main())`. Ctrl-C cancels `main`, and the
`async with` blocks of the example remove what it created on the way out:
sandboxes, network rules, registrations, secrets. A failure ends the example
with its traceback; a check that does not hold raises
`SystemExit("error: …")`, which prints the message and exits with code 1.

## What an example needs

Every example but `testing-fake-daemon` talks to the daemon of Docker
Sandboxes of the current user: run them as the user who owns it. They create
the sandboxes they need and delete them when they end.

**Kits.** A sandbox is created from a kit package, which the examples ask
of the kit cache of the client: `await client.package("shell")`, or
`client.package(kit)` for a `Kit` composed with mixins or given kit
arguments. The cache forges the package through the socket alone, without the
`sbx` CLI: on the first run the daemon pulls the image of the kit, which it
keeps as the cache of the next runs, and forging then takes a few seconds; the
package stays in memory for the run. [`kit-cache`](kit_cache.py) shows the
cache itself.

**The `sbx` CLI** is needed by [`shell-kits`](shell_kits.py), whose mixin is
written in YAML, which only the CLI reads (`KitCache(sbx="sbx")` compiles it
once, into `examples/target/kits/`); by [`agent-kit-args`](agent_kit_args.py),
which compiles the `claude` kit with its arguments (`KitCache(sbx="sbx")`,
into `examples/target/kits/`); by `kit-cache --compile`; and by the
[MCP examples](#mcp) and the
[`-mcp` variants](#the-mcp-variants) of the agents, which register their
servers with `sbx mcp add`, `mcp-remote` and `mcp-dynamic` storing the dummy
token of their server with `sbx secret set`. These also need the MCP SDK of
the `examples` dependency group, which `uv run` installs, as do
`agent-kit-forge`, `blueprint` and `app-agent`.

**A terminal** is needed by [`shell-interactive`](shell_interactive.py)
alone: it relays the local terminal to its session. The agent examples run
without one.

**A key.** The agent examples read the key of their agent from the
environment and give it to the proxy of their sandbox alone
([Coding agents](#coding-agents)). They run the agent for real, where nobody
can log in, as do `blueprint` and `app-agent`: they need a key, or a
credential the daemon holds for the kit, a Claude subscription for instance. `agent-kit-args` and
`agent-kit-forge` start no agent; `shell-secrets`, `blueprint-json` and
`testing-fake-daemon` use dummy values only.

**What an example leaves.** Most examples leave nothing behind but the kit
images on the daemon, the cache of the next sandboxes. Those that write on the
host write under `examples/target/`, which Git ignores, and leave it there to
be looked at:

| Directory | Written by |
|---|---|
| `automation/<run>/` | The unattended agents, `blueprint` and `app-agent`: the project as the agent left it (`calc`), and its pristine copy (`calc.orig`) |
| `clone/` | `shell-clone`: the repository, with the commits fetched from the sandbox (`git log sandbox/main`) |
| `forged/` | `shell-forge`: the Python mixin as a kit directory, the package saved from memory, the same kit forged into a directory; `agent-kit-forge`: its package |
| `kits/` | `agent-kit-args` and `shell-kits`: the packages the `sbx` CLI compiled, by composition, used again while the daemon runs the same `sbx` version |
| `kit-cache/` | `kit-cache`: the caches kept in a directory, the saved package and the saved mixin, emptied at every run |
| `templates/` | `shell-templates`: the image of the saved sandbox, exported to a file, removed at the end |
| `blueprint-json/` | `blueprint-json`: the spec and the workspace, replaced at every run |
| `app-host-paths/` | `app-host-paths`: the data, the copy of the calculator and the Git repository of the run |

When a kit declares a credential the daemon does not authorize, the creation
of a sandbox reports it as withheld (`Created.withheld`), and the examples
print it: the proxy injects none of its values. The daemon authorizes the
credential of a kit resolved as the CLI resolves it, which the packages of the
kit cache are; a proxied key does not depend on that authorization.

## The basics

| Example | Shows |
|---|---|
| [`base`](base.py) | Connect, list the sandboxes and count the images, create a sandbox of the `shell` kit from the package of the kit cache, run a command, delete it: the shape of every program written with the client |
| [`daemon`](daemon.py) | A client configured before it connects (socket, deadlines, version policy); what a program reads to watch the daemon: health, settings changed from their default, log levels, disk usage, network policy, internal state and diagnostics; a setting and a log level changed then restored; a sandbox created with CPU and memory limits and the metrics of its VM |
| [`images`](images.py) | The images of the daemon: the list, a pull followed as it happens then waited for, the details and local metadata of an image, what an unknown image gives. The tag it adds is removed |

## Shell sandboxes

| Example | Shows |
|---|---|
| [`shell-lifecycle`](shell_lifecycle.py) | The life of a sandbox step by step: a creation refused for an unknown profile, a streamed creation with a port and options, the line of a failed creation read as the stream gives it (`parse_create_event`), typed errors (`NotFoundError`, `ConflictError`, `InvalidInputError`), sessions, start and stop, desired ports replaced, a UDP port, the working directory, a deletion guarded by the identifier |
| [`shell-exec`](shell_exec.py) | Commands: outputs and exit codes, `check`, users, working directory, environment, the three ways to give a command, per-command deadlines, standard input, an execution followed by its identifier, the agent of the kit without a terminal |
| [`shell-files`](shell_files.py) | Files: a configuration file, an executable script, whole directories in both directions, tar archives as they are |
| [`shell-network`](shell_network.py) | Network policy of one sandbox: a denied host and the proxy answer, an HTTP rule narrowed to a method and a path, the rules of the sandbox, checks, activity log. The rules go with the sandbox |
| [`shell-policy`](shell_policy.py) | The policy beyond one sandbox: a global rule added, checked and removed by identifier, failures inside a success, hosts a rule cannot name refused with their reason (`HostPattern`, `InvalidHostPatternError`) and before anything is sent (`InvalidRequestError`), sandbox host and HTTP rules removed through the sandbox, the reload of the policy, host path permissions, approval prompts. The global policy ends as it began |
| [`shell-ports`](shell_ports.py) | A web server in the sandbox (`serve` of [`tools.py`](common/programs/tools.py)), published on a port of the host and reached from it |
| [`shell-secrets`](shell_secrets.py) | Secrets pushed through the socket alone, with dummy values. Custom secrets: the proxy writes the value of a secret into a request to its host and leaves the placeholder of another, the sandbox holds no value, the secrets survive a restart and go with an empty list (checked from inside with `get` of [`tools.py`](common/programs/tools.py) and the public echo service `postman-echo.com`). A secret held as a `pydantic.SecretStr`, handed over as it is. A proxied key (`ProxiedKey`): its placeholder in a variable from the creation, the key written by the proxy once pushed. Service credentials: recorded by the daemon, never in the sandbox. The answer of the daemon to each update (`CredentialsOutcome`), and the credentials it withholds |
| [`shell-ssh`](shell_ssh.py) | SSH through the socket: the greeting read through the tunnel of the library, then the SSH client of the system with the example itself as its `ProxyCommand` (`SshTunnel.proxy_stdio`, what `fastsandbox ssh-proxy` does), as `agent` and as `root`, with no key and nothing written to `~/.ssh`. The server accepts any user: the socket is the boundary |
| [`shell-clone`](shell_clone.py) | Clone mode (`client.create(workspace=…, clone=True)`): the sandbox works on a private clone of a repository, the source read-only; the agent commits there, and the host fetches the commits with `git fetch` through a relay of `git upload-pack` in the sandbox, the example run again |
| [`shell-templates`](shell_templates.py) | A sandbox saved as an image, a new sandbox started from it with its changes (from a creation request stored as JSON), the image exported to a file chunk by chunk (`Images.export_stream`), removed and loaded back |
| [`shell-kits`](shell_kits.py) | A mixin kit of the examples ([`example-mixin`](kits/example-mixin/spec.yaml), YAML) compiled once by the `sbx` CLI (`KitCache(sbx="sbx")`), then added to running sandboxes: in place (the kit list stays as it was), by a swap of the container (work in progress kept, kit list updated), then both by hand from the parts of the package |
| [`shell-forge`](shell_forge.py) | A kit package forged through the socket alone, without the `sbx` CLI (`KitForge`): the shell kit rebuilt from its published image, a mixin written in Python (`KitDescriptor`, `LifecycleStep`: an install command given the variables of the MCP gateway, a startup command in the background, a host allowed and one denied), also saved as a kit directory (`Mixin.save`), and one read from its directory ([`json-mixin`](kits/json-mixin/spec.yaml), JSON, `Mixin.read`). Kits named as the CLI takes them (`KitRef`); the package shown to be a creation request and its images, the request assembled from its parts (`CreateRequest.for_agent`) and the package assembled by hand (`KitPackage.in_memory`, `PackageImage.in_memory`); the base kit of the saved package composed again (`KitForge.forge_over_base`). What the forge refuses before anything is forged: a mixin that declares what it may not, with its kit and its reason (`InvalidKitError`), a kit only the CLI resolves (`KitForge.check`), a file of the host that cannot be read (`HostFileError`). The package forged in memory, its images too, and tied to the API of the daemon (`KitPackage.suits`); both mixins run in the sandbox, the network rules of the first applied by the daemon and removed with the sandbox; the package saved into a directory (`KitPackage.save`), the kit forged straight into another, both opened again |
| [`shell-interactive`](shell_interactive.py) | An interactive shell relayed to the local terminal, window resizing included |
| [`shell-events`](shell_events.py) | The daemon event stream: the replay of recent state up to its sync marker, then live events while a sandbox is created, used and deleted |

## MCP

The MCP gateway of a sandbox, checked from where its agent uses it: inside the
sandbox. Each example runs [`mcp_client.py`](common/programs/mcp_client.py), a
minimal MCP client over streamable HTTP, in a shell sandbox against
`http://mcp-gateway.docker.internal/mcp`, and removes what it registered and
stored when it ends. The MCP servers of the examples run on the host, built
with the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
([`common/mcp.py`](common/mcp.py)).

| Example | Shows |
|---|---|
| [`mcp-gateway`](mcp_gateway.py) | A local server (`sbx mcp add --command`) checked against the MCP policy of the daemon, loaded through the socket, its tools listed and called from the sandbox, the gateway port refusing the host, the server unloaded |
| [`mcp-remote`](mcp_remote.py) | A remote server over streamable HTTP (`--url`) behind a bearer token the gateway takes from the `sbx` secret store: called from the sandbox, which never holds the token, then the token rotated |
| [`mcp-static`](mcp_static.py) | A sandbox created with a static MCP set (`CreateRequest.with_static_mcp_servers`): served without a load, and closed to additions from inside |
| [`mcp-dynamic`](mcp_dynamic.py) | The gateway's own tools used from inside: `mcp-find` finds a server registered on the host, `mcp-add` loads it, `mcp-exec` calls a tool by name |

The local server is the example itself: `sbx` starts it as
`python <example> mcp-serve`, with the Python of the environment of the
examples, and it serves MCP on standard input and output. The HTTP server of
`mcp-remote` and `mcp-dynamic` listens on a loopback port of the host, for the
gateway only, with a dummy token made for the run.

What the examples of `docker-sandbox` measured on `sbx` v0.54.0, and these
check again:

- The gateway answers inside the sandbox only: its port on the host answers
  `401 Unauthorized`, since the proxy of the sandbox adds the credential.
- Besides the tools of its servers, a gateway offers `mcp-find`, `mcp-add`,
  `mcp-config-set`, `mcp-exec` and `code-mode`. Tools are not prefixed by
  server: `mcp-add` refuses a server whose tool names are already taken.
- A server added from inside with `mcp-add` stays loaded: the socket lists it
  among the `servers` of the gateway, and later sessions offer it, until the
  program unloads it. An agent can thus load any server registered on the
  host; a static gateway offers only `mcp-exec` and `code-mode`, so a runner
  that must fix the MCP servers of a sandbox creates it with a static set.
- `sbx mcp add --url` probes the server: one that answers `401` without OAuth
  metadata is refused, so a header secret is stored before the registration.
  The first connection adds a `mcp:<server>:<placeholder>:endpoint` entry that
  binds the secret to the URL and outlives it; the examples remove both.
- A gateway fills the header when it connects to the server and keeps that
  connection: a rotated secret is used once the server is unloaded and loaded
  again.

## Coding agents

Three examples per agent `sbx` knows, one task each, as a program gives it: one
prompt, no terminal, and a check of what comes back that does not trust the
agent. All three work on the same small project, a calculator in POSIX shell
whose `sub` adds ([`common/task/`](common/task)).

| Example | What the agent does | What the program checks |
|---|---|---|
| `agent-<agent>` | Reviews `calc.sh`, and writes its findings to `review.json` | The findings, read back as Python data, point at the bug |
| `agent-<agent>-mcp` | Reads issue #1 of a tracker served on the host over MCP, finds its cause in the code, and comments on the issue | The comment is in the tracker, written through its tool |
| `agent-<agent>-automation` | Fixes the bug, in a project mounted from the host | The tests pass again ([Unattended agents](#unattended-agents)) |

```sh
just example agent-claude
just example agent-claude-mcp
just example agent-claude-automation
```

Each gets the kit of its agent, published as `docker.io/sbx/<agent>:latest`,
from the kit cache of the client, forged without the `sbx` CLI, and runs the
agent with `AgentRunner.prompt`: the command of the profile of the agent
(`Agent.headless`), with the program and the run options its kit declares, in
a working directory of the sandbox, with no terminal and its input closed, under
a deadline. It returns the exit code and the output of the agent, which the
example summarizes ([`common/summary.py`](common/summary.py)). The project is
copied into the sandbox with `Sandbox.write_file`: nothing of the host is
mounted, and the sandbox is deleted at the end, on an error or Ctrl-C too.

| Agent | Examples | Credential read from the environment |
|---|---|---|
| Claude Code | [`agent-claude`](agent_claude.py), [`agent-claude-mcp`](agent_claude_mcp.py), [`agent-claude-automation`](agent_claude_automation.py) | `ANTHROPIC_API_KEY` |
| Codex | [`agent-codex`](agent_codex.py), [`agent-codex-mcp`](agent_codex_mcp.py), [`agent-codex-automation`](agent_codex_automation.py) | `OPENAI_API_KEY` or `CODEX_API_KEY` |
| OpenCode | [`agent-opencode`](agent_opencode.py), [`agent-opencode-mcp`](agent_opencode_mcp.py), [`agent-opencode-automation`](agent_opencode_automation.py) | Any of the provider keys below |
| GitHub Copilot | [`agent-copilot`](agent_copilot.py), [`agent-copilot-mcp`](agent_copilot_mcp.py), [`agent-copilot-automation`](agent_copilot_automation.py) | `COPILOT_GITHUB_TOKEN`, `GH_TOKEN` or `GITHUB_TOKEN` |
| Cursor | [`agent-cursor`](agent_cursor.py), [`agent-cursor-mcp`](agent_cursor_mcp.py), [`agent-cursor-automation`](agent_cursor_automation.py) | `CURSOR_API_KEY` |
| Devin | [`agent-devin`](agent_devin.py), [`agent-devin-mcp`](agent_devin_mcp.py), [`agent-devin-automation`](agent_devin_automation.py) | `DEVIN_API_KEY` |
| Docker Agent | [`agent-docker-agent`](agent_docker_agent.py), [`agent-docker-agent-mcp`](agent_docker_agent_mcp.py), [`agent-docker-agent-automation`](agent_docker_agent_automation.py) | Any of the provider keys below |
| Droid | [`agent-droid`](agent_droid.py), [`agent-droid-mcp`](agent_droid_mcp.py), [`agent-droid-automation`](agent_droid_automation.py) | `FACTORY_API_KEY` |
| Kiro | [`agent-kiro`](agent_kiro.py), [`agent-kiro-mcp`](agent_kiro_mcp.py), [`agent-kiro-automation`](agent_kiro_automation.py) | `KIRO_API_KEY`, given to the agent as is: `sbx` knows no service secret for Kiro |

Provider keys: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` (or
`GOOGLE_API_KEY`), `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `MISTRAL_API_KEY`,
`NEBIUS_API_KEY`, `XAI_API_KEY`. The keys of each agent are those of its
profile, `fastsandbox.Agent.keys` (`Agent.CLAUDE.keys` for Claude Code), as
`docker-sandbox-kit` writes it: the services whose key the agent takes, and
the variables it reads each one from. They are the keys `FastSandbox.agent`
gives the agents of an application.

A key found in the environment reaches the agent through the proxy of its
sandbox alone, in three calls the example makes itself.
`ProxiedKey.for_service` makes it a key for the hosts the kits of the package
declare for its service, `api.anthropic.com` for `anthropic`; a key whose
service no kit of the sandbox declares is left out, with the reason. The
sandbox is created with its placeholder, `sbx-cs-…`, in the variable the agent
reads (`with_proxied_key` on the creation request). Once the sandbox runs,
`Sandbox.push_proxied_keys` gives the proxy every key in one call, and the
proxy writes each in place of its placeholder in the requests to its hosts.
The agent never sees a key, nothing is stored, and the keys go with the
sandbox. Kiro reads `KIRO_API_KEY`, which `sbx` knows no service for:
`AgentRunner` gives it to the agent process as is, with its run
(`Agent.KIRO.forwarded_env`), and its value is visible inside the sandbox.

Without a key, the agent uses the credential the daemon holds for its kit, a
Claude subscription for instance, which the proxy injects into every sandbox
of that kit, those of the examples included. Whether an API key stored with
`sbx secret set <service>` reaches a sandbox created through the socket was
not measured: export the key instead. The examples never read it, and cannot
tell whether there is one. A credential the daemon withholds instead is
printed at creation; a proxied key does not depend on it. Without any
credential, nobody can log in: the agent fails, and so does the example.

### Kit arguments

[`agent-kit-args`](agent_kit_args.py) chooses the model and the effort of the
`claude` kit, the arguments it declares, when the `sbx` CLI compiles the kit
(`KitCache(sbx="sbx")` given a `Kit(args=…)`, as `sbx create --kit-arg
model=…`): the CLI checks their values, a value the kit refuses failing the
compilation (`KitCompileError`) before anything is created, and the sandbox
gets them as `CLAUDE_MODEL` and `CLAUDE_REASONING_EFFORT`, and in
`~/.claude/settings.json`. The package stays under `examples/target/kits/` for
the next runs. It starts no agent and uses no credential.

[`agent-kit-forge`](agent_kit_forge.py) makes the same sandbox from a package
forged into a directory with `KitForge`, an argument the kit does not declare
refused too, and gives Claude Code MCP servers by a mixin (`Mixin.mcp`),
registered at install time with `claude mcp add`: nothing is written on the
host, and nothing is registered with the daemon. The MCP server of the
examples is served by the script on a loopback port of the host, which the
sandbox reaches at `host.docker.internal`, with a bearer token random at every
run, given at creation (`McpServer.env`). From inside the sandbox, the MCP
client of the examples uses it as Claude Code would, at the URL and with the
header it registered in `~/.claude.json`: it lists the tools and calls `sum`,
and the server checks the token of every request. The mixin also registers a
remote server, whose bearer is read from a variable of the sandbox and which
is never called, and a stdio server, a Python program the example starts in
the sandbox as Claude Code would; the servers are printed in the JSON form a
program in another language declares them in. The kit is resolved as the CLI
resolves it, so the daemon authorizes the `anthropic` credential it declares:
the example checks that the creation withholds nothing, and never starts
Claude Code, so that no credential is sent.

### The MCP variants

The `-mcp` examples give the agent a service of the host: an issue tracker,
served over MCP by the script of the example itself
([`common/mcp.py`](common/mcp.py)), over issues kept in a file under
`examples/target/tracker/`, which opens with issue #1, the bug of the project.
The example registers the script as a local MCP server, started with
`mcp-serve --tracker FILE` (`sbx mcp add`, checked first against the MCP policy
of the daemon with `client.mcp.check_registration`), loads it into the gateway
of the sandbox (`Sandbox.load_mcp_server`), and runs the agent on the issue: it
reads it with `read_issue`, finds its cause in the code copied into the
sandbox, and answers with `comment_issue`. The program then reads the tracker:
the comment can only be there if the agent called the tool. When `sbx` starts
the script as the server, it serves MCP on standard input and output instead.
The registration is removed when the example ends. That the kit of an agent
points it at the gateway was measured for `claude`, `copilot` and `opencode`;
for the others, an agent that finds no tool of the tracker makes the example
fail, saying so.

## Unattended agents

The `-automation` examples run an agent the way a runner does: one prompt, no
terminal, a deadline, and a verification that does not trust the agent. Each
writes a small project whose test suite fails ([`common/task/`](common/task),
written by [`common/project.py`](common/project.py)) under
`examples/target/automation/<run>/calc` on the host, and mounts it as the
workspace of a throw-away sandbox, with a pristine copy mounted read-only for
the diff. It runs the tests, which fail, then the agent in its
non-interactive mode, which changes the files of the host, as with `sbx run`;
then it runs the tests again and prints the diff and the hosts the agent
reached. A prompt given on the command line replaces the default task; the
example fails when the tests still fail, or when the agent outlasts its
deadline.

```sh
just example agent-claude-automation
just example agent-codex-automation "Add a div operation to calc.sh, with its tests"
```

| Agent | Example | Non-interactive command |
|---|---|---|
| Claude Code | [`agent-claude-automation`](agent_claude_automation.py) | `claude --dangerously-skip-permissions -p <prompt> --output-format stream-json --verbose` |
| Codex | [`agent-codex-automation`](agent_codex_automation.py) | `codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --json <prompt>` |
| OpenCode | [`agent-opencode-automation`](agent_opencode_automation.py) | `opencode run --auto <prompt>` |
| GitHub Copilot | [`agent-copilot-automation`](agent_copilot_automation.py) | `copilot --yolo -p <prompt> --no-ask-user` |
| Cursor | [`agent-cursor-automation`](agent_cursor_automation.py) | `cursor-agent --yolo -p <prompt> --trust --output-format stream-json` |
| Droid | [`agent-droid-automation`](agent_droid_automation.py) | `droid exec --auto high -o stream-json <prompt>` |
| Devin | [`agent-devin-automation`](agent_devin_automation.py) | `devin --permission-mode dangerous --respect-workspace-trust=false -p <prompt>` |
| Kiro | [`agent-kiro-automation`](agent_kiro_automation.py) | `kiro chat --trust-all-tools --no-interactive <prompt>` |
| Docker Agent | [`agent-docker-agent-automation`](agent_docker_agent_automation.py) | `docker-agent run --yolo --exec <prompt>` |

The command is the headless command of the profile of the agent,
`Agent.headless(package.agent, prompt)`: the program and its run options come
from the kit itself (`KitPackage.agent`), the non-interactive flags from the
documentation of each agent, linked from each example. It is the command
`ctx.agent.prompt(...)` runs in an [agent task](#applications). The example
starts it with `Sandbox.attach` and relays its output as it comes: text as it
is, JSON events one line each ([`common/summary.py`](common/summary.py)). A
credential is required, since nobody can log in: the keys of the table above,
given through the proxy as in the other agent examples, or the credential the
daemon holds for the kit, a Claude subscription or a secret stored with
`sbx secret set` for instance; without any, the example says so and the agent
fails. Kiro has no service in `sbx`, so `KIRO_API_KEY` is passed to the agent
process as is and is visible inside the sandbox.

The network of the sandbox is not narrowed to the hosts of the agent: a
sandbox rule cannot override the global `default-allow-all` rule, since deny
rules take precedence over allow rules. The examples report instead what the
agent reached, from the activity log of the proxy.

### The same task, as a spec

[`blueprint`](blueprint.py) runs the task of `agent-claude-automation` from a
sandbox spec (`SandboxSpec`), launched in one call: the kit forged without the
CLI, the project as the workspace and its copy read-only, the MCP tools of the
examples served on the host with a token the launch draws for this sandbox
(`Lease.mcp_token`), a host refused from the creation, and the keys of the agent
read from the environment (`with_agent_keys`, `Keys.from_env`), which reach the
agent through the proxy alone. Leaving the `async with` block of the launch
shuts the lease down, on an error or Ctrl-C too. The work is checked as in the
other examples, then the report of the launch is printed: it never holds a key
or a token. [`app-agent`](#applications) declares the same task as an agent
task of a FastSandbox application.

```sh
just example blueprint
```

## Kits and sandbox specs

The kits and the sandbox specs of the library, beyond what one sandbox needs.

| Example | Shows |
|---|---|
| [`kit-cache`](kit_cache.py) | The kits of the library end to end. Kits named as `sbx create` names them (an agent, an image, a name without a slash) and checked with `KitForge.check` before any pull. A composition of the `shell` kit and a mixin written in Python forged into a `KitCache` held in memory, then into one kept in a directory, the image pulls of each call counted through a relay of the socket: the second call comes from the cache, a changed mixin is another composition, `refresh` forges again, and a later cache finds the packages of the directory while they suit the daemon (`KitPackage.suits`). A package saved from memory into a directory and opened again; the mixin saved and read back as `sbx create --kit` reads one. MCP servers of the three kinds (on the host, remote, stdio), their JSON forms, and the mixins that register them in Claude Code, Copilot and OpenCode (`Mixin.mcp`). A sandbox created from the package of the directory cache, the mixin checked in it; a sandbox spec that names no base kit (`SandboxSpec()`) launched on the package held in memory with `launch_package`, nothing written for it. With `--compile` only, the composition compiled with the `sbx` CLI, ahead of time with `fastsandbox kits compile`, then taken from a `KitCache(sbx="sbx")`, and a mixin written in Python forged over every kit of that compiled package (`KitForge.forge_over`) |
| [`blueprint-json`](blueprint_json.py) | A sandbox spec written by another program as JSON, in the form of `docker-sandbox-blueprint`: a shell sandbox, a directory of the host as its workspace, host and HTTP rules, an API key for one host, variables, resources. Read with `SandboxSpec.from_json`; refusals that name their rule and its field (`InvalidSpecError`), from an unknown field to a rule that would keep the key from its host and a further mount without a workspace; `check` against the daemon, without pulling or writing anything; the value of the key given with `Keys` and checked with `check_keys`, a missing value and a misspelt variable refused. Two sandboxes launched from the one spec with one `KitCache`, the kit forged once, each with a placeholder of its own in place of the key; the report of the launch as JSON; the spec written back with `to_json`, which reads back as the same spec, and the keys of an agent written into the spec of a package with `with_keys_of`. No agent runs, and the key is a dummy value |

```sh
just example kit-cache
just example kit-cache --compile
just example blueprint-json
```

## Testing without Docker Sandboxes

| Example | Shows |
|---|---|
| [`testing-fake-daemon`](testing_fake_daemon.py) | A FastSandbox application and client code tested against `FakeDaemon`, the fake daemon of `fastsandbox.testing`, without changing them: the environment of the process pointed at the fake; what commands print, decided with `on_exec`; the requests the fake recorded (`requests_to`) and the files and sandboxes it holds. The `shell` kit forged against the published kits of the fake, a package of `fake_package` that needs no forge, a route of the daemon answered with a `Response`, a `PublishedKit` added and a forge refused by the kit policy of the fake. A task run, its network rules and its sandbox removed; an agent task, the command a prompt runs and the proxied key of the agent, its dummy value never in the sandbox, then the agent itself played by `on_exec` and its events read back. What the fake does not do: SSH tunnels answered 501, the event stream 404 |

It runs anywhere: no Docker Sandboxes, no `sbx` CLI, no network, no key. Each
check is a plain `assert`, printed as it passes; in a test suite, each step
would be a test function.

```sh
just example testing-fake-daemon
```

## Applications

FastSandbox, the framework of fastsandbox: an application declares tasks on
typed functions, and each run of a task gets a throw-away sandbox, launched
from the sandbox spec its options describe and removed when the run ends. The
function runs on the host, in the process; what runs in the sandbox is what it
asks through `ctx.sandbox`.

| Example | Shows |
|---|---|
| [`app-tasks`](app_tasks.py) | An application and its tasks: the options of a task (kit, network rules, variables, CPUs and memory) applied as a sandbox spec applies them, a refused host among them; inputs and results validated from the signature, Pydantic models and their JSON schemas; `Context` and `Sandbox` injected; invalid inputs refused with `pydantic.ValidationError` before any sandbox exists; four runs at once under `max_concurrency`; a run that outlasts its timeout (`SandboxTimeoutError`), its sandbox removed; `async with app:`, so that the runs share one client. Eight sandboxes, none left |
| [`app-host-paths`](app_host_paths.py) | Directories of the host given to tasks: `Uploaded` copies one into the sandbox, `Mounted` mounts one read-only, `WorkspaceDir` mounts the workspace read-write, and `WorkspaceDir(clone=True)` gives the sandbox a private Git clone. What the tasks bring back: a file read with `read_text`, a directory copied with `download_dir`, and the commits of the clone as a patch the host applies with `git am`. It needs Git on the host |
| [`app-dependencies`](app_dependencies.py) | A lifespan and the state it yields to every run; `Depends` on a plain function, an async one and a generator that cleans up after the task, a dependency of a dependency, a value computed once per run and shared, another one asked for apart (`use_cache=False`); the `Context` of a run: `run_id`, the logs of `ctx.log`, progress reported to the caller, `state`, the lease and its report; a synchronous task, run in a worker thread, which reaches the sandbox through `ctx.wait` |
| [`app-agent`](app_agent.py) | An agent task (`@app.agent("claude", ...)`): Claude Code fixes the project of the unattended agents, mounted as its workspace with a copy read-only, with the MCP tools of the examples served on the host, registered with a token drawn for each run (`ctx.mcp_token`) and refused to every other request, a network refusal, and its key through the proxy; `ctx.agent` drives it, and the tests, the diff and the requests the tools received decide. It runs the agent for real, for a few minutes, and needs a credential |
| [`app-cli`](app_cli.py) | The `fastsandbox` command line on an application it finds by the path of its file: `tasks` and their options, `run` with inputs given as options or as one JSON object (`--input`), a model printed as JSON, an unknown task, and `info`, the report on the daemon. Run as a script, the example runs each command through `fastsandbox.cli.main([...])` and checks what it prints |

```sh
just example app-tasks
uv run fastsandbox tasks examples/app_cli.py
uv run fastsandbox run examples/app_cli.py greet --name sandbox --shout
```

## `common`

[`common/`](common/__init__.py) holds only what is not a use of the library:
the plumbing that would hide what an example shows if it were written there.
The examples run from the repository root, with `examples/` first on the
module path, and import it as `common`.

| Module | Holds |
|---|---|
| [`terminal.py`](common/terminal.py) | The local terminal relayed to an interactive session: raw mode, window size, the end of input |
| [`mcp.py`](common/mcp.py) | The MCP server of the examples, served on the host over HTTP, or on standard input and output when `sbx` starts the script, with the issue tracker of the `-mcp` examples; its registration with the `sbx` CLI; the MCP client the examples run inside a sandbox |
| [`summary.py`](common/summary.py) | The JSON events an agent writes, turned into one readable line each |
| [`project.py`](common/project.py) | The project of the agent examples, a calculator whose test suite fails: its files, and, for the unattended agents, the project and its pristine copy written on the host |
| [`programs/`](common/programs/__init__.py) | The scripts run inside sandboxes |
| [`task/`](common/task) | The files of the task |

The programs run inside a sandbox, [`tools.py`](common/programs/tools.py) (a
web server and an HTTP client through the proxy of the sandbox) and
[`mcp_client.py`](common/programs/mcp_client.py), are scripts an example copies
into the sandbox with `Sandbox.write_file`, where the examples of
`docker-sandbox` build static musl binaries. `tools.py` is of the Python
standard library alone, run with the `python3` the kits ship. `mcp_client.py`
is the client of the official MCP Python SDK, as the examples of
`docker-sandbox` use the official Rust SDK: it declares the SDK as inline
script metadata, and `uv run`, which the kits ship too, installs it in the
sandbox on first use, from the package index, through the proxy of the
sandbox.
