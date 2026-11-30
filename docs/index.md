---
title: Home
template: home.html
hide:
  - navigation
  - toc
---

fastsandbox is a Python package for
[Docker Sandboxes](https://docs.docker.com/ai/sandboxes/): a typed async
client of its daemon, and FastSandbox, a framework in which a function runs in
a throw-away sandbox at each call. Docker Sandboxes provides the isolation, a
microVM per sandbox; fastsandbox drives it from Python and decides what
crosses into each sandbox: host directories, network rules, credentials.

## Install

```sh
uv add fastsandbox      # or: pip install fastsandbox
```

- **Requires** Docker Sandboxes on the machine, its daemon running for your
  user, on Linux or macOS, and Python 3.12 or newer. fastsandbox connects to
  the socket of the daemon and does nothing without it.
- **Status**: alpha. The API may change before 1.0, and each release supports
  a range of versions of the private socket API of the daemon. See
  [Compatibility](overview/compatibility.md).

## A task in a sandbox

=== "A command"

    ```python title="first_app.py"
    --8<-- "docs_src/tasks/first_app.py"
    ```

    `fastsandbox run first_app.py uname` creates a sandbox from the `shell`
    kit, runs `uname -sm` in it, prints the result and removes the sandbox.

=== "A coding agent"

    ```python title="agent.py"
    --8<-- "docs_src/agents/explain_project.py"
    ```

    `fastsandbox run agent.py explain --repo .` runs Claude Code on a private
    clone of the repository, in its own sandbox; your directory is not
    changed. It needs a Claude subscription or an Anthropic API key.

The function runs on the host, in your process; only what it asks the sandbox
to run, a command or an agent, runs inside it.

## Start here

<div class="grid cards" markdown>

-   :lucide-terminal:{ .lg .middle } __Run a command__

    ---

    A sandbox, one command, its output, and the sandbox gone. No AI account
    needed.

    [:lucide-arrow-right: Quickstart](get-started/first-steps.md)

-   :lucide-list-checks:{ .lg .middle } __Run a task__

    ---

    A typed function run in a fresh sandbox at each call, from Python or the
    command line.

    [:lucide-arrow-right: Your first task](get-started/first-task.md)

-   :lucide-bot:{ .lg .middle } __Run a coding agent__

    ---

    Claude Code, Codex or seven other agents at work on a private clone of a
    repository.

    [:lucide-arrow-right: Your first coding agent](get-started/quickstart.md)

-   :lucide-package:{ .lg .middle } __Build an environment__

    ---

    Kits and mixins: the tools, files and allowed hosts a sandbox starts
    with.

    [:lucide-arrow-right: Kits](client/kits.md)

</div>

## What it gives you

- **Tasks from functions.** `@app.task` and `@app.agent` declare the kit,
  network rules, deadline and credentials of each run's sandbox; the
  signature validates the inputs and the result.
  [FastSandbox](framework/index.md)
- **Every route of the daemon, typed.** An async client with Pydantic models
  for every payload, and an error class for each kind of failure.
  [The client](client/index.md)
- **Coding agents, one way.** The nine agents `sbx` knows, run unattended,
  streamed event by event, or in an interactive session.
  [Agents](framework/agents.md)
- **Network rules per sandbox.** Hosts allowed or denied for one sandbox, on
  top of the daemon's global policy, which they do not replace.
  [Network model](concepts/network.md)
- **Keys held by the proxy.** For most agents, an API key goes to the proxy of
  one sandbox, which writes it into the requests to its service; the sandbox
  holds a placeholder. [Credentials](concepts/credentials.md)
- **Tests without a daemon.** A fake daemon serves the socket API in memory,
  for any CI. [Testing](guides/testing.md)

fastsandbox is an independent project, not affiliated with Docker, Inc.
[Why fastsandbox](overview/why.md) · [Architecture](overview/design.md) ·
[Security model](guides/security.md)
