"""What a task asks for in its signature: a lifespan and its state, dependencies, the context.

A task asks for what it needs by annotating its parameters. One annotated `Context` receives the
context of the run: its identifier, its logger, a way to report progress to the caller, the state
of the application, and the lease that owns its sandbox. One annotated
`Annotated[T, Depends(function)]` receives what `function` gives for this run: a plain function
returns a value, a generator yields one and cleans up after the task. A dependency asks for what
it needs the same way, other dependencies included, and the value of a function is computed once
per run, shared by every parameter that asks for it.

What lives longer than a run belongs to the lifespan of the application: it runs around its
life, and what it yields is the state every run reads. A synchronous task runs in a worker
thread, and reaches the sandbox, whose methods are coroutines, through `ctx.wait`.

What the example does:

1. It shows the logs of the tasks, which `ctx.log` writes.
2. It starts the application: the lifespan creates the journal the runs share.
3. It runs `count_lines` twice, each run with its own sandbox and its own dependencies: a
   scratch directory shared by two parameters, another one asked for apart, a file written into
   the first, and the progress of the run reported to the caller.
4. It runs `disk_usage`, a synchronous task, in a worker thread.
5. It stops the application: the lifespan reads the journal one last time.

It needs Docker Sandboxes running for the current user; the first run forges the `shell` kit, its
image pulled once. It creates three sandboxes, one per run, and leaves nothing behind.

Run it with:

    just example app-dependencies
"""

from __future__ import annotations

import contextlib
import logging
import threading

# FastSandbox reads the annotations of a dependency when a run resolves it, the return
# annotation included: the types they name are imported for real, not for type checking alone.
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Annotated, Any

from pydantic import BaseModel

import fastsandbox
from fastsandbox import Context, Depends, FastSandbox, Sandbox

LINES = "one\ntwo\nthree\n"
"""What the dependency `input_file` writes into the scratch directory of a run."""

RUNS = 2
"""How many times the example runs `count_lines`."""

STEPS = 3
"""How many steps `count_lines` reports to its caller."""


@dataclass
class Journal:
    """What the runs did, kept by the lifespan for the life of the application.

    Attributes:
        entries: One line per event, in order.
    """

    entries: list[str] = field(default_factory=list)

    def add(self, entry: str) -> None:
        """Adds `entry` to the journal."""
        self.entries.append(entry)


@contextlib.asynccontextmanager
async def lifespan(app: FastSandbox) -> AsyncIterator[dict[str, Any]]:
    """Runs around the life of the application, on the host: what it yields is the state."""
    journal = Journal()
    print(f"lifespan: {app.name} starts, with an empty journal")
    yield {"journal": journal}
    print(f"lifespan: {app.name} stops, its journal holds {len(journal.entries)} entries:")
    for entry in journal.entries:
        print(f"  {entry}")


app = FastSandbox("app-dependencies", kit="shell", lifespan=lifespan)
"""The application, given its lifespan."""


class Counted(BaseModel):
    """What a run of `count_lines` saw.

    Attributes:
        run_id: The identifier of the run.
        sandbox: The name of the sandbox of the run.
        created: The identifier the daemon gave the sandbox when the lease launched it.
        kits: The kits of the sandbox, as the launch reports them.
        python: The Python of the sandbox, given by a plain dependency.
        scratch: The scratch directory, shared by two parameters.
        other: The scratch directory asked for apart.
        path: The file a dependency wrote into the shared scratch directory.
        lines: The lines of that file.
    """

    run_id: str
    sandbox: str
    created: str
    kits: list[str]
    python: str
    scratch: str
    other: str
    path: str
    lines: int


class DiskUsage(BaseModel):
    """What the synchronous task `disk_usage` reports.

    Attributes:
        usage: The disk usage of the directory, as `du -sh` prints it.
        thread: The thread the function ran in.
        main: Whether that thread is the main thread of the program.
    """

    usage: str
    thread: str
    main: bool


def get_journal(ctx: Context) -> Journal:
    """A plain synchronous dependency: the journal of the lifespan, from the state of the run.

    It runs on the event loop: a synchronous dependency is to stay short, or be `async`.
    """
    journal: Journal = ctx.state["journal"]
    return journal


async def python_version(sandbox: Sandbox) -> str:
    """A plain async dependency: the version of the Python of the sandbox."""
    output = await sandbox.exec(["python3", "--version"], check=True)
    return output.stdout.strip()


async def scratch_dir(
    sandbox: Sandbox, journal: Annotated[Journal, Depends(get_journal)]
) -> AsyncIterator[str]:
    """A generator dependency: a scratch directory in the sandbox, removed once the task ends.

    The code after `yield` runs when the task has ended, before the sandbox is removed. When the
    task raised, its error is raised at the `yield`: what must run in every case goes in the
    `finally` around it.
    """
    output = await sandbox.exec(["mktemp", "-d"], check=True)
    path = output.stdout.strip()
    journal.add(f"created {path} in {sandbox.name}")
    try:
        yield path
    finally:
        await sandbox.exec(["rm", "-rf", path])
        journal.add(f"removed {path} from {sandbox.name}")


async def input_file(sandbox: Sandbox, scratch: Annotated[str, Depends(scratch_dir)]) -> str:
    """A dependency of a dependency: a file written into the scratch directory of the run."""
    path = f"{scratch}/input.txt"
    await sandbox.write_file(path, LINES)
    return path


@app.task(timeout="2m")
async def count_lines(
    ctx: Context,
    path: Annotated[str, Depends(input_file)],
    scratch: Annotated[str, Depends(scratch_dir)],
    other: Annotated[str, Depends(scratch_dir, use_cache=False)],
    python: Annotated[str, Depends(python_version)],
    journal: Annotated[Journal, Depends(get_journal)],
) -> Counted:
    """Counts the lines of a file that the dependencies of the run prepared."""
    # Every parameter is injected: the task has no input. `input_file` and `scratch` depend on
    # `scratch_dir`, computed once for the run, so the file lies in `scratch`; `other` asks for
    # it with `use_cache=False`, which calls the function again.
    await ctx.report_progress(1, STEPS, "dependencies ready")
    ctx.log(f"run {ctx.run_id}: counting the lines of {path}")
    output = await ctx.sandbox.exec(["wc", "-l", path], check=True)
    await ctx.report_progress(2, STEPS, "lines counted")
    # The lease owns the sandbox of the run: the answer of its creation, and what the launch
    # did, which never holds the value of a key or of a token.
    created = ctx.lease.created
    report = ctx.lease.report
    ctx.logger.info("count_lines [%s] launched from the kits %s", created.name, report.kits)
    journal.add(f"{ctx.task.name} run {ctx.run_id[:8]} counted {path}")
    await ctx.report_progress(3, STEPS, "done")
    return Counted(
        run_id=ctx.run_id,
        sandbox=ctx.sandbox.name,
        created=created.id,
        kits=report.kits,
        python=python,
        scratch=scratch,
        other=other,
        path=path,
        lines=int(output.stdout.split()[0]),
    )


@app.task(timeout="2m")
def disk_usage(
    ctx: Context, journal: Annotated[Journal, Depends(get_journal)], path: str = "/usr/lib"
) -> DiskUsage:
    """Reports the disk usage of a directory of the sandbox, from synchronous code."""
    # A plain `def` runs in a worker thread, so that it does not block the event loop. The
    # methods of the sandbox are coroutines: `ctx.wait` runs one on the event loop of the run,
    # and returns its result. A thread cannot be interrupted: past its timeout, the run raises
    # and removes the sandbox, but the function goes on until it returns. Commands run as the
    # user `agent`, so the directory is one it reads whole: `/etc` holds `/etc/ssl/private`,
    # which only `root` reads, and `du` would fail on it.
    output = ctx.wait(ctx.sandbox.exec(["du", "-sh", path], check=True))
    ctx.wait(ctx.report_progress(1, 1, f"measured {path}"))
    thread = threading.current_thread()
    journal.add(f"{ctx.task.name} measured {path} in the thread {thread.name}")
    return DiskUsage(
        usage=output.stdout.split()[0],
        thread=thread.name,
        main=thread is threading.main_thread(),
    )


def show_progress(progress: float, total: float | None, message: str | None) -> None:
    """A plain progress handler: prints what the run reports."""
    of = f"/{total:g}" if total is not None else ""
    print(f"  progress {progress:g}{of}: {message}")


async def main() -> None:
    """Runs the example."""
    # 1. Show the logs of the tasks. `ctx.log` writes to the logger of the task,
    # `fastsandbox.task.<name>`, with the names of the task and of the sandbox; `ctx.logger` is
    # that logger. The progress is also logged there, at the debug level.
    logging.basicConfig(level=logging.WARNING, format="  log %(name)s: %(message)s")
    logging.getLogger("fastsandbox.task").setLevel(logging.INFO)
    print("step 1: the logs of the tasks are shown")

    # 2. Start the application. `async with app:` connects one client and enters the lifespan
    # once: every run inside the block reads the state it yielded, `ctx.state`, which is also
    # `app.state` while the application is started. An application not started enters its
    # lifespan for each run, each with a state of its own.
    async with app:
        journal: Journal = app.state["journal"]
        print(f"step 2: the application is started, its state holds {', '.join(app.state)}")
        await run_count_lines(journal)
        await run_disk_usage()
        # 5. Stop the application: leaving the block runs the code of the lifespan after its
        # `yield`, which prints the journal.
        print("step 5: the application stops")
    if app.state:
        raise SystemExit("error: the state outlives the application")


async def run_count_lines(journal: Journal) -> None:
    """Step 3: two runs of `count_lines`, each with its own sandbox and dependencies."""
    # 3. Run the task twice. Its dependencies are resolved for each run, in the order of the
    # parameters, once its sandbox is ready and before its timeout starts: each run has its own
    # scratch directories. `on_progress` receives what the run reports with
    # `ctx.report_progress`; it may be a plain function or, as here, a coroutine function.
    received: list[str] = []

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        """Prints what the run reports, and keeps it."""
        received.append(message or "")
        show_progress(progress, total, message)

    runs: list[Counted] = []
    for number in range(1, RUNS + 1):
        print(f"step 3: run {number} of count_lines")
        counted: Counted = await app.run("count_lines", on_progress=on_progress)
        print(f"  run {counted.run_id[:8]} in {counted.sandbox}, identifier {counted.created}")
        print(f"  {counted.python}; kits {', '.join(counted.kits)}")
        print(f"  {counted.path}: {counted.lines} lines; apart: {counted.other}")
        if counted.lines != LINES.count("\n"):
            raise SystemExit(f"error: wc counted {counted.lines} lines")
        if not counted.path.startswith(f"{counted.scratch}/"):
            raise SystemExit(f"error: {counted.path} is not in the shared {counted.scratch}")
        if counted.other == counted.scratch:
            raise SystemExit("error: use_cache=False gave the shared scratch directory")
        runs.append(counted)
    if len({counted.run_id for counted in runs}) != RUNS:
        raise SystemExit("error: two runs share an identifier")
    if len(received) != RUNS * STEPS:
        raise SystemExit(f"error: the caller received {len(received)} progress reports")
    # The generator dependencies cleaned up after each task, before its sandbox went: the
    # journal of the lifespan, shared by the runs, says so.
    for counted in runs:
        for directory in (counted.scratch, counted.other):
            if f"removed {directory} from {counted.sandbox}" not in journal.entries:
                raise SystemExit(f"error: {directory} of {counted.sandbox} was never removed")
    print(f"  the scratch directories of both runs were removed; {len(received)} reports came")


async def run_disk_usage() -> None:
    """Step 4: a synchronous task, run in a worker thread."""
    # 4. Run the synchronous task. The caller awaits it as any other: the thread is the
    # business of the application. A plain progress handler receives its report.
    usage: DiskUsage = await app.run("disk_usage", path="/usr/lib", on_progress=show_progress)
    print(f"step 4: /usr/lib of the sandbox takes {usage.usage}, in the thread {usage.thread}")
    if usage.main:
        raise SystemExit("error: the synchronous task ran in the main thread")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the run
    # under way removes its sandbox on the way out, after its generator dependencies cleaned up.
    fastsandbox.run(main())
