# Quickstart

A coding agent at work on one of your repositories, in a throw-away sandbox, in
five minutes. The agent here is Claude Code; every other agent `sbx` knows
follows the same steps with its own name and key.

!!! tip "Using Claude Code?"

    Install the [fastsandbox plugin](claude-code.md) and run
    `/fastsandbox:new-project`: Claude sets the project up with you, tests
    included.

## 1. Install Docker Sandboxes

fastsandbox runs nothing by itself: it connects to the socket of `sandboxd`,
the daemon of Docker Sandboxes, and asks it for sandboxes. Docker Sandboxes
must be installed on your machine, with its daemon running for your user.
Install it with the [Docker documentation](https://docs.docker.com/ai/sandboxes/),
then check that it answers:

```sh
sbx version
```

You also need:

- **Python 3.12** or newer, and [uv](https://docs.astral.sh/uv/) or pip;
  `uv python install 3.14` installs one.
- **A Claude subscription or an Anthropic API key**, for Claude Code.

## 2. Install fastsandbox

=== "uv"

    ```sh
    uv add fastsandbox
    ```

=== "pip"

    ```sh
    pip install fastsandbox
    ```

Then check that the package reaches the daemon:

```sh
fastsandbox info
```

It prints the socket it found, the version of `sbx`, and the API version of
the daemon beside the range this release supports, its maximum excluded, as
in `(supported >=0.52.0, <0.53.0)`. An error here means Docker
Sandboxes is not installed or its daemon is not running for your user. A
daemon whose API version fastsandbox was not checked against still exits 0,
with a warning on standard error, `sandboxd speaks API …, which this release
of fastsandbox was not audited on`: check that `api` is in the range, since
outside it `connect()` and every task raise
[`UnsupportedVersionError`][fastsandbox.exceptions.UnsupportedVersionError].
See [Troubleshooting](../guides/troubleshooting.md).

## 3. Write the agent task

Create `agent.py` at the root of the repository the agent should work on:

```python title="agent.py" linenums="1" hl_lines="9 10 13-17 19"
--8<-- "docs_src/agents/explain_project.py"
```

- **Line 9**: [`@app.agent("claude")`][fastsandbox.FastSandbox.agent] declares
  a task whose sandbox runs Claude Code, with a deadline of fifteen minutes.
- **Line 10**: the `repo` input is the directory you pass on the command line.
  [`WorkspaceDir(clone=True)`][fastsandbox.WorkspaceDir] gives the sandbox a
  private Git clone of it: the agent may change and commit anything, your
  repository stays as it is. The directory must be a Git repository.
- **Lines 13 to 17**: [`ctx.agent.prompt(...)`][fastsandbox.AgentRunner.prompt]
  runs the agent once on the prompt, unattended, and waits for it to end. The
  agent does not ask before it edits a file or runs a command: the sandbox is
  what makes that safe.
- **Line 19**: the task reads the file the agent wrote, in the clone, and
  returns it.

## 4. Run it

From the root of the repository:

```sh
export ANTHROPIC_API_KEY=sk-ant-...   # not needed with a Claude subscription
fastsandbox run agent.py explain --repo .
```

**With a Claude subscription, no API key is needed.** Leave
`ANTHROPIC_API_KEY` unset: Claude Code then uses the subscription Docker
Sandboxes holds, once you have signed in with it under `sbx` (`sbx run claude`,
then `/login`). Like a key, it stays with the proxy: the sandbox never holds it.

A few minutes later, the explanation of your project is printed. Nothing on
your machine has changed: the clone, the file and the sandbox are gone.

## What just happened

```mermaid
sequenceDiagram
    participant Y as You
    participant F as fastsandbox
    participant S as Sandbox
    Y->>F: fastsandbox run agent.py explain --repo .
    F->>F: validate the inputs
    F->>F: forge the claude kit, without the sbx CLI
    F->>S: create from the claude kit, with a clone of the repository and a placeholder of the key
    F->>S: give the API key to the proxy, for this sandbox only
    F->>S: run Claude Code on the prompt
    S-->>F: EXPLAINED.md
    F->>S: remove the sandbox, the clone and the key
    F-->>Y: the explanation
```

The API key never enters the sandbox: it goes to the proxy of that sandbox
alone, which writes it into the requests Claude Code sends to Anthropic; the
agent only sees a placeholder. The sandbox is removed whatever happens, an
error, a timeout or Ctrl-C included.

## Try another agent

The task reads a file rather than the output of the agent, so it works with any
agent: change `"claude"` to `"codex"`, export its key, and run again: its kit
is forged on the first run.

```sh
export OPENAI_API_KEY=sk-...
fastsandbox run agent.py explain --repo .
```

The agents and the keys each one reads are listed on the
[agents page](../framework/agents.md#the-agents).

## Next

<div class="grid cards" markdown>

-   :lucide-git-branch:{ .lg .middle } __Let it change your code__

    ---

    Workspace, clone or copy: how the agent gets the code, and how its work
    comes back, checked by your tests.

    [:lucide-arrow-right: Give it a repository](../agents/repository.md)

-   :lucide-shield:{ .lg .middle } __Decide what it can reach__

    ---

    Network rules for its sandbox alone, and the hosts it reached, read after
    the run.

    [:lucide-arrow-right: Control its network](../agents/network.md)

-   :lucide-activity:{ .lg .middle } __Watch it work__

    ---

    Its events as they come, progress for the caller, and the sandbox kept to
    look inside.

    [:lucide-arrow-right: Follow its work](../agents/follow.md)

-   :lucide-users:{ .lg .middle } __Run several agents__

    ---

    Two agents on the same issue, side by side, and which patch passes the
    tests.

    [:lucide-arrow-right: Run several agents](../agents/several.md)

</div>
