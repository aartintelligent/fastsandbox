# The agents and how a task runs them

Full page: https://aartintelligent.github.io/fastsandbox/framework/agents/

`@app.agent("<kit>")` declares a task whose sandbox runs a coding agent. The
agents are those `sbx` knows, by the name of their kit: `fastsandbox.Agent`, a
`StrEnum` (`Agent.CLAUDE == "claude"`), whose profiles are those of
`docker-sandbox-kit`.

## The agents

| Kit | Agent | Credentials read from the environment (first set wins within a row) | Unattended output |
|---|---|---|---|
| `claude` | Claude Code | `ANTHROPIC_API_KEY` | JSON lines |
| `codex` | Codex | `OPENAI_API_KEY`, else `CODEX_API_KEY` | JSON lines |
| `copilot` | GitHub Copilot | `COPILOT_GITHUB_TOKEN`, else `GH_TOKEN`, else `GITHUB_TOKEN` | Text |
| `cursor` | Cursor | `CURSOR_API_KEY` | JSON lines |
| `devin` | Devin | `DEVIN_API_KEY` | Text |
| `docker-agent` | Docker Agent | The model provider keys, below | Text |
| `droid` | Droid | `FACTORY_API_KEY` | JSON lines |
| `kiro` | Kiro | None through the proxy; `KIRO_API_KEY` is set in the sandbox | Text |
| `opencode` | OpenCode | The model provider keys, below | Text |

Model provider keys (`docker-agent`, `opencode`), each given when set:
`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` (else
`GOOGLE_API_KEY`), `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `MISTRAL_API_KEY`,
`NEBIUS_API_KEY`, `XAI_API_KEY`.

The sandbox of each run is launched from a spec that names the keys of the
agent (`Agent.keys`, each optional); every key found in the
environment goes to the proxy of that sandbox only (`ProxiedKey`): the sandbox
holds a placeholder in the variable, the proxy writes the key in the requests
to the hosts the kit declares for its service, and it goes with the sandbox,
whatever the daemon authorizes. A key whose service no kit declares is left
out, whatever the kit of the task (the agent's own, an image, a `KitPackage`, a
kit the CLI compiles); `ctx.lease.report.keys` says where each went. Nothing
set: the credential the daemon
holds for the kit applies, a
subscription or a secret stored with `sbx secret set`; one it withholds gets
nothing from the proxy, and the run logs a warning naming it on the logger of
the task, `fastsandbox.task.<name>`.
`kiro`'s `KIRO_API_KEY` is set in the sandbox and given to the agent process
that `prompt` and `stream` start: its value is visible in the sandbox.

## API

```text
FastSandbox.agent(agent, *, name=None, kit=None, network=None, mcp=(),
                  timeout=None, env=None, cpus=None, memory=None, keep=False,
                  description=None, max_concurrency=None)
```

- `agent`: an `Agent` or the kit name of the agent; another name, or `shell`,
  raises `TaskError` at declaration.
- `kit`: a `Kit` or a kit name; `Kit(base=agent)` by default. It must describe
  an agent, or the run raises `TaskError`.
- `mcp`: `McpServer`s registered in the agent of each run (see tools.md);
  `ctx.mcp_token(name)` gives the token of a server of the host.

`ctx.agent` is an `AgentRunner` (a parameter annotated `AgentRunner` receives
the same object). In a task declared with `@app.task`, `ctx.agent` raises
`TaskError`.

| `AgentRunner` member | What it does |
|---|---|
| `AgentRunner(sandbox, agent, kit_agent)` | Built by the run; outside a task, from a `Sandbox`, an `Agent` and the `KitAgent` of its package or lease (`package.agent`, `lease.agent`). |
| `name` | The kit name of the agent, e.g. `"claude"`. |
| `agent`, `kit_agent`, `sandbox` | The `Agent`, the `KitAgent` its kit declares (program, run options), the sandbox. |
| `command(prompt) -> list[str]` | The command an unattended run on `prompt` would run, without running it; `TaskError` when the kit declares no program for an unattended run (also for `prompt` and `stream`). |
| `await prompt(prompt, *, timeout=None, working_dir=None, env=None) -> AgentRun` | Runs the agent once, without a terminal, and waits. `timeout` (seconds, `timedelta` or `"15m"`) raises `SandboxTimeoutError` (`operation` `agent run`); an exit code that does not come within 10 s of the end of the output raises one too (`execution exit`); `working_dir` defaults to the sandbox's; `env` adds variables. |
| `async for item in stream(prompt, *, working_dir=None)` | Same command; yields each line of standard output as it comes, parsed as JSON for JSON-lines agents (a line that is not JSON stays text). No `timeout` argument: bound it with the task's `timeout`. |
| `await session(*args, tty=True, size=None) -> Interactive` | Starts the agent interactively, as `sbx run AGENT -- args` does. |

`AgentRun` (a frozen Pydantic model): `exit_code: int`, `ok` (exit code 0),
`stdout: str`, `stderr: str`, `events: list` (the parsed JSON lines of
`stdout`, for JSON-lines agents; empty otherwise). There is no "final answer"
field: for Claude Code, take the `result` field of the last event of type
`result`, or ask the agent to write a file.

`Agent` (a `StrEnum` of the ten agents `sbx` knows, `shell` included), its
profile from `docker-sandbox-kit`: `keys: tuple[AgentKey, ...]` (the API keys
it takes), `forwarded_env: tuple[str, ...]` (the variables it reads a key from
that `sbx` knows no service for, `KIRO_API_KEY`), and
`headless(kit_agent, prompt) -> Headless | None` (its unattended run, `None`
for `shell`).

`AgentKey(service, env)` (frozen dataclass): an `sbx` service name and the
environment variables that may hold its value, in order of preference.

`Headless(command, output)` (frozen dataclass): the command of one unattended
run, the prompt included, and what it writes, `"jsonl"` or `"text"`.

The unattended command is the program and the run options the kit declares,
followed by the profile's arguments: `claude -p <prompt> --output-format
stream-json --verbose`, `codex exec --dangerously-bypass-approvals-and-sandbox
--skip-git-repo-check --json <prompt>`, `copilot -p <prompt> --no-ask-user`,
`cursor -p <prompt> --trust --output-format stream-json`, `devin -p <prompt>`,
`docker-agent --exec <prompt>`, `droid exec --auto high -o stream-json
<prompt>`, `kiro --no-interactive <prompt>`, `opencode run --auto <prompt>`
(for `codex`, `droid` and `opencode` the profile builds the whole command after
the program). The kit's run options let the agent edit files and run commands
without asking: the sandbox is what makes that safe.

## Choosing the kit and the model

`kit=Kit(base="claude", args={...})` composes the agent's kit with kit
arguments (`sbx create --kit-arg`), or with `mixins=(...)`: directories, or
`Mixin`s written in Python (see the client skill). The `claude` kit
declares `model` and `reasoningEffort`, whose values the forge checks as the
CLI does (`InvalidKitError`). Each composition is forged once and kept apart
from the plain kit; a mixin changed is forged again.

## Example

```python
from pathlib import Path
from typing import Annotated

from fastsandbox import Context, FastSandbox, Kit, WorkspaceDir

app = FastSandbox("quickstart")


@app.agent(
    "claude",
    kit=Kit(base="claude", args={"model": "claude-haiku-5-5"}),
    timeout="15m",
)
async def explain(ctx: Context, repo: Annotated[Path, WorkspaceDir(clone=True)]) -> str:
    """Has Claude Code explain a project, working on a private clone of it."""
    workdir = str(repo.resolve())
    run = await ctx.agent.prompt(
        "Explain what this project does in twenty lines at most, "
        "and write the explanation to EXPLAINED.md.",
        timeout="10m",
        working_dir=workdir,
    )
    if not run.ok:
        return f"the agent exited with {run.exit_code}"
    return await ctx.sandbox.read_text(f"{workdir}/EXPLAINED.md")
```

```sh
export ANTHROPIC_API_KEY=sk-ant-...
fastsandbox run app.py explain --repo .   # the claude kit is forged on the first run
```

## Gotchas

- Changing the agent is changing the kit name and the exported key; a task that
  reads a file rather than the agent's output works for every agent.
- The profiles are those of the crate: to run another agent, use one of the
  nine kit names, not a new profile.
- `stream` and `prompt` read standard output only; standard error is in
  `AgentRun.stderr` for `prompt` and dropped by `stream`.
- A wrong or missing key usually shows as an agent that exits non-zero: check
  `run.ok` and `run.stderr` (never print the environment).
- Testing: against the fake daemon (`FakeDaemon`, in the testing module), the declaration,
  the keys pushed (the custom secrets of `POST /sandbox/{name}/credentials`),
  `ctx.lease.report` and `agent.command(prompt)` can be checked, and `prompt`,
  `stream` and `session` run: its `on_exec` handler answers the command of the agent.
