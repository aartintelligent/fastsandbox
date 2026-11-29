"""The `fastsandbox` command line, on an application it finds by its path: run, tasks and info.

This module is itself an application: the `fastsandbox` command finds it by the path of the
file, and in it the object named `app`. Its two tasks are run from a shell, their inputs given
as options, and the command prints their result. From the repository root, where `uv run` puts
the command of the package on the `PATH`:

    uv run fastsandbox tasks examples/app_cli.py
    uv run fastsandbox run examples/app_cli.py greet --name sandbox --shout
    uv run fastsandbox run examples/app_cli.py count --words '["one", "two", "three"]'
    uv run fastsandbox run examples/app_cli.py count --input '{"words": ["a", "bb"]}'
    uv run fastsandbox info

Run as a script, its `main` runs those commands through `fastsandbox.cli.main([...])`, the
function behind the command, and shows and checks what each prints: the tasks and their
options, a string result, a model printed as JSON, every input given as one JSON object, the
options of a task, an unknown task, and the report on the daemon. Loading the application does
not run `main`, which only runs as a script.

It needs Docker Sandboxes running for the current user; the first run forges the `shell` kit,
its image pulled once. Each `fastsandbox run` creates one sandbox, removed when the task ends.

Run it with:

    just example app-cli
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import shlex

from pydantic import BaseModel

import fastsandbox
import fastsandbox.cli
from fastsandbox import Context, FastSandbox

APP = os.path.relpath(__file__)
"""This file, as the command line names it from the current directory."""

app = FastSandbox("app-cli", kit="shell")
"""The application the command line finds in this file: the object named `app`.

A file holding a single `FastSandbox` instance needs no such name; one holding several is named
as `path/to/file.py:name`, and a module importable from the current directory as
`package.module:name`.
"""


class Words(BaseModel):
    """The words `count` kept.

    Attributes:
        kept: The words of at least `min_length` letters, in order.
        count: How many there are.
    """

    kept: list[str]
    count: int


@app.task(timeout="1m")
async def greet(ctx: Context, name: str, shout: bool = False) -> str:
    """Greets someone from inside a sandbox, loudly with --shout."""
    text = f"hello, {name}!"
    output = await ctx.sandbox.exec(["echo", text.upper() if shout else text], check=True)
    return output.stdout.strip()


@app.task(timeout="1m")
async def count(ctx: Context, words: list[str], min_length: int = 1) -> Words:
    """Keeps the words of at least `min_length` letters, sorted out by `awk` in a sandbox."""
    await ctx.sandbox.write_file("/tmp/words.txt", "".join(f"{word}\n" for word in words))
    output = await ctx.sandbox.exec(
        ["awk", "-v", f"min={min_length}", "length($0) >= min", "/tmp/words.txt"], check=True
    )
    kept = output.stdout.split()
    return Words(kept=kept, count=len(kept))


def fastsandbox_command(*args: str) -> tuple[int, str]:
    """Runs `fastsandbox args` in this process, and returns its exit status and what it printed.

    `fastsandbox.cli.main` takes the arguments that follow `fastsandbox` and returns the exit
    status. What it prints on its standard output is captured, to be checked; its errors go to
    the standard error of the example. `argparse` ends a `--help` with `SystemExit`, whose code
    is the status.
    """
    print(f"$ fastsandbox {shlex.join(args)}")
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        try:
            status = fastsandbox.cli.main(list(args))
        except SystemExit as exit:
            status = exit.code if isinstance(exit.code, int) else 1
    printed = buffer.getvalue()
    print("".join(f"  {line}\n" for line in printed.splitlines()), end="")
    print(f"  exit status {status}")
    return status, printed


async def main() -> None:
    """Runs the example."""
    # Each command runs in a worker thread: `fastsandbox run` and `fastsandbox info` run their
    # work on an event loop of their own, as a command does, which cannot be started from the
    # running loop of `main`.

    # 1. List the tasks. `fastsandbox tasks` imports the application, without connecting to the
    # daemon, and prints each task: its kind and kit, the first line of its description, and
    # its inputs as options, required or with their default. `name_with_underscores` becomes
    # `--name-with-dashes`.
    status, printed = await asyncio.to_thread(fastsandbox_command, "tasks", APP)
    if status != 0 or "greet  (task, kit shell)" not in printed:
        raise SystemExit("error: fastsandbox tasks does not list greet")
    if "--min-length  int, default 1" not in printed:
        raise SystemExit("error: fastsandbox tasks does not list the option --min-length")
    print("step 1: the tasks are listed, without a daemon")

    # 2. Run a task, its inputs given as options. The first word after `run` is the application
    # when another word follows and it ends with `.py`, holds a `:` or names a file; the next is
    # the task. A `bool` input is a pair of flags, `--shout` and `--no-shout`. The values are
    # strings until the input model of the task validates them. A string result is printed as
    # it is.
    status, printed = await asyncio.to_thread(
        fastsandbox_command, "run", APP, "greet", "--name", "sandbox", "--shout"
    )
    if status != 0 or printed.strip() != "HELLO, SANDBOX!":
        raise SystemExit(f"error: greet printed {printed!r}")
    print("step 2: greet ran in a sandbox of its own, and printed its result")

    # 3. A list as an option: a value that starts with `[` or `{` is read as JSON. A Pydantic
    # model is printed as indented JSON, which a program can read back. The application is
    # named here with `:app`, as a file that holds several is.
    words = json.dumps(["one", "two", "three", "four"])
    status, printed = await asyncio.to_thread(
        fastsandbox_command, "run", f"{APP}:app", "count", "--words", words, "--min-length", "4"
    )
    if status != 0 or Words.model_validate_json(printed).kept != ["three", "four"]:
        raise SystemExit(f"error: count printed {printed!r}")
    print("step 3: count printed its result as JSON")

    # 4. Every input as one JSON object, with `--input`; an option given along with it
    # overrides its key, here `min_length`.
    inputs = json.dumps({"words": ["a", "bb", "ccc"], "min_length": 1})
    status, printed = await asyncio.to_thread(
        fastsandbox_command, "run", APP, "count", "--input", inputs, "--min-length", "2"
    )
    if status != 0 or Words.model_validate_json(printed).kept != ["bb", "ccc"]:
        raise SystemExit(f"error: count printed {printed!r}")
    print("step 4: the option --min-length overrode the key of --input")

    # 5. The options of a task, with `--help` after its name: no sandbox is created.
    status, printed = await asyncio.to_thread(fastsandbox_command, "run", APP, "count", "--help")
    if status != 0 or "--min-length MIN_LENGTH" not in printed:
        raise SystemExit("error: the help of count does not list --min-length")
    print("step 5: the help of count lists its inputs")

    # 6. An unknown task. An error of fastsandbox, a `TaskError` here, is printed as
    # `fastsandbox: <message>` on the standard error, and the command exits with status 1; an
    # invalid input ends it with the traceback of its `ValidationError`, Ctrl-C with status 130.
    status, _ = await asyncio.to_thread(fastsandbox_command, "run", APP, "deploy")
    if status != 1:
        raise SystemExit(f"error: an unknown task exits with status {status}, not 1")
    print("step 6: an unknown task fails with status 1, naming the tasks there are")

    # 7. Report on the daemon: the socket, the version of `sbx`, the API version against the
    # range this release supports, the sandboxes, and where the kits are kept. `-v`, before the
    # command, logs what fastsandbox does; `python -m fastsandbox` is the same command.
    status, printed = await asyncio.to_thread(fastsandbox_command, "info")
    if status != 0 or not printed.startswith("socket"):
        raise SystemExit("error: fastsandbox info does not report the socket")
    print("step 7: fastsandbox info reports the daemon")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the task
    # under way removes its sandbox on the way out.
    fastsandbox.run(main())
