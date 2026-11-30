---
description: "Declare a typed task that FastSandbox runs in a fresh sandbox at each call, from the command line or Python."
---

# Your first task

The [quickstart](first-steps.md) drove a sandbox step by step. In this
tutorial, the same kind of work becomes a **task**: a function under a
decorator, which FastSandbox runs in a fresh sandbox at each call, with its
input validated before the sandbox exists and its result validated after. You
then run it from the command line and from Python.

## What you need

The project of the [quickstart](first-steps.md), or any project with
fastsandbox installed and Docker Sandboxes running. No AI account and no API
key.

## 1. Write the task

Create `count_words.py` in the project:

```python title="count_words.py" linenums="1" hl_lines="8 16 17 20"
--8<-- "docs_src/get_started/count_words.py"
```

- **Line 8**: [`FastSandbox("tutorial")`][fastsandbox.FastSandbox] creates
  the application that holds the tasks. Its name starts the names of their
  sandboxes: a run of `count_words` creates `tutorial-count-words-` followed
  by a random suffix.
- **Lines 11 to 13**: the result is a Pydantic model, validated when the task
  returns.
- **Line 16**: [`@app.task`][fastsandbox.FastSandbox.task] declares the task
  and its sandbox: the `shell` kit, and a deadline of five minutes for the
  call of the function.
- **Line 17**: the parameters drive the rest. `ctx: Context` is injected by
  its annotation, the [`Context`][fastsandbox.Context] of the run, whose
  `ctx.sandbox` is the sandbox; `text: str` is an input, validated before the
  sandbox is created.
- **Lines 19 and 20**: the command runs in the sandbox. The text is quoted
  with `shlex.quote`, so that it reaches `printf` as a single argument
  whatever it holds; `check=True` raises
  [`CommandFailedError`][fastsandbox.exceptions.CommandFailedError] on a
  non-zero exit code.
- **Line 18**: the docstring describes the task on the command line.

!!! info "Where the code runs"

    The function runs on the host, in your process, with your user's rights:
    it is not isolated. Only the command it passes to `ctx.sandbox.exec(...)`
    runs in the sandbox. Keep host-side code to orchestration, and send
    anything you do not trust into the sandbox.

## 2. Run it from the command line

`fastsandbox tasks` lists the tasks of a file and their inputs, without
creating a sandbox:

```console
$ uv run fastsandbox tasks count_words.py
count_words  (task, kit shell)
    Counts the words of a text with `wc`, run in the sandbox.
    --text  str, required
```

`fastsandbox run` runs one, its inputs given as options, and prints the
result as JSON:

```console
$ uv run fastsandbox run count_words.py count_words --text "one two three"
{
  "text": "one two three",
  "words": 3
}
```

## 3. Run it from Python

The script ends with [`fastsandbox.run(...)`][fastsandbox.run], which runs a
task from synchronous code:

```console
$ uv run python count_words.py
text='one two three' words=3
```

In async code, the same run is `await app.run("count_words", text="...")`.
[Running tasks](../framework/running.md) covers every way, several runs at
once included.

## What a run does

```mermaid
sequenceDiagram
    participant P as Your program (host)
    participant F as FastSandbox (host)
    participant D as sandboxd
    participant S as Sandbox
    P->>F: count_words(text="one two three")
    F->>F: validate the input
    F->>D: create the sandbox from the shell kit, hold a session
    F->>F: call the function, under the timeout
    F->>S: printf ... | wc -w
    S-->>F: 3
    F->>D: remove the sandbox
    F->>F: validate the result
    F-->>P: WordCount(text=..., words=3)
```

The run removes its sandbox when the function returns, raises, times out or
is cancelled. A sandbox is left behind when the process is killed, or when
the removal fails: a run that ended well then logs a warning on the logger of
the task and keeps its result, and a failed run notes the failure on its
error. The [lifecycle page](../concepts/lifecycle.md) details each case, and
[What a run does](../framework/index.md#what-a-run-does) every step.

## A task on a project

The same steps run the tests of a project of yours, on a copy of it:

```python title="run_tests.py" linenums="1" hl_lines="16 18"
--8<-- "docs_src/tasks/run_tests.py"
```

- **Line 16**: `network=Network.allow("pypi.org")` adds `pypi.org` to what the
  global policy of the daemon allows; it confines the sandbox only where that
  policy denies the rest (see the [network model](../concepts/network.md)).
  The deadline is ten minutes.
- **Line 18**: `Annotated[Path, Uploaded("/work")]` copies the contents of the
  directory into `/work` once the sandbox runs: the tests run on a copy, and
  nothing comes back to the host. `command` is an input with a default.

```sh
uv run fastsandbox run run_tests.py run_tests --repo . --command "make test"
```

## If it fails

| Symptom | Cause |
|---|---|
| `fastsandbox: invalid inputs of task count_words: --text: Field required` | An input is missing or of the wrong type: the message names its option. Nothing was created, and the command exits with status 2. |
| [`CommandFailedError`][fastsandbox.exceptions.CommandFailedError] | The command exited with a non-zero code; `exit_code`, `stdout` and `stderr` say why. |
| [`SandboxTimeoutError`][fastsandbox.exceptions.SandboxTimeoutError] | The function ran past its `timeout`. |

## Next

- [Your first coding agent](quickstart.md): a task whose sandbox runs a
  coding agent.
- [FastSandbox](../framework/index.md): tasks, inputs and outputs, host
  directories, network rules and dependencies, one page each.
- [Testing](../guides/testing.md): this task tested against the fake daemon,
  without Docker Sandboxes.
