---
description: "Run Claude Code, or another coding agent, on a private clone of a repository in a throw-away sandbox."
---

# Your first coding agent

In this tutorial, a coding agent explains one of your repositories, working on
a private clone of it in a throw-away sandbox. The agent here is Claude Code;
every other agent `sbx` knows follows the same steps with its own name and
key. If you have not run a sandbox yet, start with the
[quickstart](first-steps.md), which needs no AI account.

!!! warning "Before you start"

    - **It costs money.** The agent calls the API of its provider, billed to
      your API key or counted against your subscription, every run.
    - **The output varies.** A language model writes it: two runs give two
      different explanations.
    - **Use a repository you may share with the provider.** The agent reads
      the files of the clone and sends what it needs to its service. A demo
      repository, or a copy of yours, is the safe first choice.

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
- **A Git repository** for the agent to work on: the task clones it, and
  refuses a directory that is not one.
- **Internet access**: the first run pulls the image of the `claude` kit, and
  the agent reaches its service through the proxy of its sandbox.

## 2. Install fastsandbox

The `fastsandbox` command runs the task. Install it as a tool, so that the
repository of the agent stays as it is:

=== "uv"

    ```sh
    uv tool install fastsandbox
    ```

    Or run it without installing anything, as `uvx fastsandbox ...` in place
    of `fastsandbox ...` below.

=== "pip"

    ```sh
    pip install fastsandbox
    ```

    In an environment of your own, active in the shell that runs the
    commands below.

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

```python title="agent.py" linenums="1" hl_lines="10 11 14-18 19-20 22"
--8<-- "docs_src/agents/explain_project.py"
```

- **Line 10**: [`@app.agent("claude")`][fastsandbox.FastSandbox.agent] declares
  a task whose sandbox runs Claude Code, with a deadline of fifteen minutes.
- **Line 11**: the `repo` input is the directory you pass on the command line.
  [`WorkspaceDir(clone=True)`][fastsandbox.WorkspaceDir] gives the sandbox a
  private Git clone of it: the agent may change and commit anything, your
  repository stays as it is. The directory must be a Git repository.
- **Lines 14 to 18**: [`ctx.agent.prompt(...)`][fastsandbox.AgentRunner.prompt]
  runs the agent once on the prompt, unattended, and waits for it to end. The
  agent does not ask before it edits a file or runs a command: the sandbox
  and the clone are what contain it.
- **Lines 19 and 20**: an agent that fails, one that cannot sign in for
  instance, writes nothing; the task raises
  [`TaskError`][fastsandbox.exceptions.TaskError] with what the agent said,
  rather than miss the file.
- **Line 22**: the task reads the file the agent wrote, in the clone, and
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

The explanation of your project is printed: twenty lines at most, worded
differently at each run. Once the daemon holds the image of the `claude` kit,
the run takes well under a minute on a small repository; the first run also
waits for the image to be pulled. Your repository is unchanged: the
agent worked on a clone inside the sandbox, and the clone and the file it
wrote were removed with the sandbox when the run ended.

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

The API key of Claude Code never enters the sandbox: it goes to the proxy of
that sandbox alone, which writes it into the requests Claude Code sends to
Anthropic, and the agent only sees a placeholder. The agent can still make
calls billed to that key, as long as the sandbox lives. Not every agent works
this way: the [credentials page](../concepts/credentials.md) names the
exceptions.

The run removes the sandbox when the task returns, raises, times out or is
cancelled, one Ctrl-C included. It cannot when the process is killed, by
`kill` too, or the machine stops: `sbx ls` then shows the sandbox, named
`quickstart-explain-` and a random suffix, and `sbx rm NAME` removes it. See
[Sandbox lifecycle](../concepts/lifecycle.md).

!!! info "Where the code runs"

    The function `explain` runs on the host, in your process. Claude Code,
    and every command it runs, run in the sandbox, with its approvals turned
    off. The sandbox and the clone keep your machine and your repository out
    of its reach; the task declares no network rule, so it reaches what the
    global policy of the daemon allows, and the key the proxy writes for it
    stays usable while it runs. See the [security model](../guides/security.md).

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

The pages of [Coding agents](../agents/repository.md) take each decision of
an agent task in turn; the [security model](../guides/security.md) says what
the sandbox does and does not contain.

<div class="grid cards" markdown>

-   :lucide-git-branch:{ .lg .middle } __Let it change your code__

    ---

    Workspace, clone or copy: how the agent gets the code, and how its work
    comes back, checked by your tests.

    [:lucide-arrow-right: Working with repositories](../agents/repository.md)

-   :lucide-shield:{ .lg .middle } __Decide what it can reach__

    ---

    Network rules for its sandbox alone, on top of the global policy, and
    the hosts it reached, read before the run ends.

    [:lucide-arrow-right: Restrict network access](../agents/network.md)

-   :lucide-activity:{ .lg .middle } __Watch it work__

    ---

    Its events as they come, progress for the caller, and the sandbox kept to
    look inside.

    [:lucide-arrow-right: Stream agent events](../agents/follow.md)

-   :lucide-users:{ .lg .middle } __Run several agents__

    ---

    Two agents on the same issue, side by side, and which patch passes the
    tests.

    [:lucide-arrow-right: Run agents concurrently](../agents/several.md)

</div>
