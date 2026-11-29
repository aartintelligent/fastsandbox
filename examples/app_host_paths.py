"""Directories of the host given to the tasks of an application: copied, mounted, cloned.

A task often works on files of the host: a project to test, data to read, a repository to change.
Three markers, given in `Annotated` on a `Path` input, say what happens to the directory the
caller passes, before the function runs:

- `Uploaded(target)` copies its contents into the sandbox, under `target`: the copy is the
  sandbox's own, and goes with it;
- `Mounted(target, read_only=True)` mounts it as a further directory, which the sandbox reads
  and cannot change;
- `WorkspaceDir()` mounts it read-write as the workspace of the sandbox, at its own path: what the
  sandbox changes there changes the host, during the run. `WorkspaceDir(clone=True)` gives the
  sandbox a private Git clone of the repository instead, and the host repository stays as it is.

The work done in a copy or a clone goes with the sandbox when the run ends: what the caller keeps
is what the task brings back, here a file read with `read_text`, a directory copied to the host
with `download_dir`, and a patch of the commits of the clone, which the example applies on the
host with `git am`.

What the example does:

1. It writes the directories of the run on the host, under `examples/target/app-host-paths/`:
   data, a copy of the calculator of `common/task/` (whose `sub` adds), and a Git repository of
   it.
2. It fixes an uploaded copy of the calculator in the sandbox, reads the fixed file back and
   downloads the copy; the files of the host are untouched.
3. It reads the data mounted read-only, and fails to write there; a further directory is
   mounted only beside a workspace, where the task writes its summary.
4. It runs the tests in the workspace, mounted read-write: their report lands on the host.
5. It fixes the calculator in a clone of the repository, commits, and returns the commit as a
   patch, which the host applies.

It needs Docker Sandboxes running for the current user, and Git on the host. The directories of
the run stay under `examples/target/app-host-paths/`, which Git ignores, to be looked at.

Run it with:

    just example app-host-paths
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel

import fastsandbox
from fastsandbox import Context, FastSandbox, Mounted, Uploaded, WorkspaceDir

TASK = Path(__file__).parent / "common" / "task"
"""The calculator the tasks work on: `calc.sh`, whose `sub` adds, and its tests, `test.sh`."""

RUNS = Path(__file__).resolve().parent / "target" / "app-host-paths"
"""Where each run of the example writes its directories on the host."""

FIX = "/^sub)/s/+/-/"
"""The `sed` script that fixes `calc.sh`: on the line of `sub`, `+` becomes `-`."""

FIXED = "sub) echo $((a - b)) ;;"
"""The line of `sub` once fixed."""

DATA = "city,celsius\nLyon,14\nOslo,6\nLima,19\n"
"""The data the sandbox reads, `temps.csv`: three rows, of total 39."""

IDENTITY = ["-c", "user.name=example", "-c", "user.email=example@example.invalid"]
"""The identity of the commits, given to Git on the command line on both sides."""

ISOLATION = ["-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
"""What keeps Git on the host from the signing and the hooks of the user."""

app = FastSandbox("app-host-paths", kit="shell")
"""The application: four tasks, one per way of giving the sandbox a directory of the host."""


class Repair(BaseModel):
    """What `fix_copy` did to its copy of the project.

    Attributes:
        failed_before: Whether the tests failed before the fix.
        passed_after: Whether they pass after it.
        calc: The fixed `calc.sh`, read back from the sandbox.
    """

    failed_before: bool
    passed_after: bool
    calc: str


class DataSummary(BaseModel):
    """What `summarize_data` read from the data, and whether it could write there.

    Attributes:
        rows: The rows of the CSV file, its header aside.
        total: The sum of its second column.
        writable: Whether the sandbox could create a file in the data.
    """

    rows: int
    total: int
    writable: bool


class Tested(BaseModel):
    """What `run_tests_in_place` saw of the workspace.

    Attributes:
        working_dir: The working directory of a command given none.
        passed: Whether the tests pass.
    """

    working_dir: str
    passed: bool


class Proposal(BaseModel):
    """A fix made in a clone of the repository, as a patch.

    Attributes:
        source_writable: Whether the sandbox could write to the repository of the host.
        passed: Whether the tests of the clone pass after the fix.
        patch: The commit of the fix, as `git format-patch` writes it.
    """

    source_writable: bool
    passed: bool
    patch: str


@app.task(timeout="2m")
async def fix_copy(
    ctx: Context, project: Annotated[Path, Uploaded("/work")], results: Path
) -> Repair:
    """Fixes a copy of the calculator in the sandbox, and copies the fixed project to `results`."""
    # The contents of `project` were copied into `/work` once the sandbox ran, before this call:
    # the copy is the sandbox's own.
    before = await ctx.sandbox.exec(["sh", "test.sh"], working_dir="/work")
    await ctx.sandbox.exec(["sed", "-i", FIX, "calc.sh"], working_dir="/work", check=True)
    after = await ctx.sandbox.exec(["sh", "test.sh"], working_dir="/work")
    # A file comes back as text; a directory is copied to the host under its own name. `results`
    # carries no marker: it is a plain value, a path of the host, where this function, which runs
    # on the host, has the copy written.
    calc = await ctx.sandbox.read_text("/work/calc.sh")
    await ctx.sandbox.download_dir("/work", results)
    return Repair(failed_before=not before.ok, passed_after=after.ok, calc=calc)


@app.task(timeout="2m")
async def summarize_data(
    ctx: Context,
    data: Annotated[Path, Mounted("/data", read_only=True)],
    report: Annotated[Path, WorkspaceDir()],
) -> DataSummary:
    """Reads the data mounted read-only at `/data`, then tries to write there.

    The daemon mounts further directories only beside a workspace, so the task takes one,
    `report`, where it writes what it read.
    """
    output = await ctx.sandbox.exec(
        [
            "awk",
            "-F,",
            "NR > 1 { rows++; total += $2 } END { print rows, total }",
            "/data/temps.csv",
        ],
        check=True,
    )
    rows, total = output.stdout.split()
    # The mount is read-only: the command fails, and the host directory stays as it is.
    touch = await ctx.sandbox.exec(["touch", "/data/written-by-the-sandbox"])
    # The workspace is mounted read-write: the summary written there is on the host at once.
    summary = f"rows={rows} total={total}\n"
    await ctx.sandbox.write_file(f"{report.resolve()}/SUMMARY.txt", summary.encode())
    return DataSummary(rows=int(rows), total=int(total), writable=touch.ok)


@app.task(timeout="2m")
async def run_tests_in_place(ctx: Context, project: Annotated[Path, WorkspaceDir()]) -> Tested:
    """Runs the tests in the workspace, and writes their report there, on the host."""
    # The workspace is mounted at its own absolute path, and is the working directory of the
    # sandbox. The parameter keeps the value the caller gave, which may be relative:
    # `project.resolve()` names the workspace inside the sandbox.
    pwd = await ctx.sandbox.exec("pwd", check=True)
    tests = await ctx.sandbox.exec(
        "sh test.sh > TESTS.txt 2>&1", working_dir=str(project.resolve())
    )
    return Tested(working_dir=pwd.stdout.strip(), passed=tests.ok)


@app.task(timeout="2m")
async def propose_fix(ctx: Context, repo: Annotated[Path, WorkspaceDir(clone=True)]) -> Proposal:
    """Fixes the calculator in a clone of the repository, and returns the commit as a patch."""
    # The clone sits at the path of the repository, with its history; the repository of the
    # host is mounted read-only at `/run/sandbox/source`.
    workdir = str(repo.resolve())
    source = await ctx.sandbox.exec(["touch", "/run/sandbox/source/written-by-the-sandbox"])
    head = await ctx.sandbox.exec(["git", "rev-parse", "HEAD"], working_dir=workdir, check=True)
    await ctx.sandbox.exec(["sed", "-i", FIX, "calc.sh"], working_dir=workdir, check=True)
    await ctx.sandbox.exec(
        ["git", *IDENTITY, "-c", "commit.gpgsign=false", "commit", "-q", "-am", "fix sub"],
        working_dir=workdir,
        check=True,
    )
    tests = await ctx.sandbox.exec(["sh", "test.sh"], working_dir=workdir)
    # The clone goes with the sandbox: its new commit leaves as a patch.
    patch = await ctx.sandbox.exec(
        ["git", "format-patch", "--stdout", f"{head.stdout.strip()}..HEAD"],
        working_dir=workdir,
        check=True,
    )
    return Proposal(source_writable=source.ok, passed=tests.ok, patch=patch.stdout)


def git(directory: Path, *args: str, stdin: str | None = None) -> str:
    """Runs `git args` in `directory` on the host, and returns its standard output.

    Raises:
        SystemExit: When Git fails.
    """
    result = subprocess.run(
        ["git", *IDENTITY, *ISOLATION, *args],
        cwd=directory,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"error: git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def prepare(run: Path) -> None:
    """Writes the directories of the run on the host: data, a workspace and a repository.

    Plain files and Git, no use of the library.
    """
    (run / "data").mkdir(parents=True)
    (run / "data" / "temps.csv").write_text(DATA)
    (run / "report").mkdir()
    shutil.copytree(TASK, run / "workspace")
    shutil.copytree(TASK, run / "repo")
    git(run / "repo", "init", "-q", "-b", "main")
    git(run / "repo", "add", ".")
    git(run / "repo", "commit", "-q", "-m", "seed")


def read(path: Path) -> str:
    """The text of the host file `path`, empty when there is none."""
    return path.read_text() if path.is_file() else ""


async def main() -> None:
    """Runs the example."""
    # 1. Write the directories of the run on the host. They are real paths: a mount names a
    # directory of the host by its absolute path, which FastSandbox resolves from the value the
    # caller gives (`~` expanded, `..` and links resolved) before the sandbox is launched.
    run = RUNS / fastsandbox.unique_name("run")
    await asyncio.to_thread(prepare, run)
    print(f"step 1: the directories of the run are in {run}")

    # The application is started once, so that the four runs share one client.
    async with app:
        await upload(run)
        await mount_read_only(run)
        await mount_workspace(run)
        await clone(run)


async def upload(run: Path) -> None:
    """Step 2: a copy of the project, fixed in the sandbox, then brought back."""
    # 2. `Uploaded("/work")` copies the contents of `common/task/` into `/work` once the sandbox
    # runs, before the function is called. `/work` is created as root and owned by the user of
    # the kit, so that it may lie where that user cannot write. The sandbox fixes its copy; the
    # task reads the fixed file back, and downloads the copy into `results/`, where
    # `download_dir` writes it under its own name, `work/`.
    results = run / "results"
    repair: Repair = await app.run("fix_copy", project=TASK, results=results)
    print(
        f"step 2: the tests of the copy failed before the fix: {repair.failed_before}, "
        f"pass after it: {repair.passed_after}"
    )
    if not (repair.failed_before and repair.passed_after) or FIXED not in repair.calc:
        raise SystemExit("error: the copy was not fixed in the sandbox")
    downloaded = await asyncio.to_thread(read, results / "work" / "calc.sh")
    print(f"  the fixed copy is downloaded to {results / 'work'}")
    if FIXED not in downloaded:
        raise SystemExit("error: the downloaded copy does not hold the fix")
    if FIXED in await asyncio.to_thread(read, TASK / "calc.sh"):
        raise SystemExit("error: the fix of the copy reached common/task/ on the host")
    print("  common/task/ on the host still has the bug: the copy was the sandbox's own")


async def mount_read_only(run: Path) -> None:
    """Step 3: data mounted read-only."""
    # 3. `Mounted("/data", read_only=True)` mounts the data directory at `/data`: the sandbox
    # reads it as it is on the host, without a copy, and cannot change it. Without `target`, a
    # mount sits at its own absolute path; without `read_only=True`, its changes reach the host.
    # The daemon mounts further directories only beside a workspace: a task with a `Mounted`
    # input and no `WorkspaceDir` is refused with an `InvalidSpecError` (the `mounts` rule of
    # the spec of its sandbox) before any sandbox exists, so this one takes a workspace too,
    # where it writes its summary.
    report = run / "report"
    summary: DataSummary = await app.run("summarize_data", data=run / "data", report=report)
    print(f"step 3: the data has {summary.rows} rows, of mean {summary.total / summary.rows:g}")
    if (summary.rows, summary.total) != (3, 39):
        raise SystemExit(f"error: the sandbox read {summary.rows} rows of total {summary.total}")
    written = await asyncio.to_thread((run / "data" / "written-by-the-sandbox").exists)
    if summary.writable or written:
        raise SystemExit("error: the sandbox wrote to the data mounted read-only")
    print("  writing to /data fails: the mount is read-only")
    landed = await asyncio.to_thread(read, report / "SUMMARY.txt")
    if landed != "rows=3 total=39\n":
        raise SystemExit(f"error: the summary on the host reads {landed!r}")
    print(f"  {report / 'SUMMARY.txt'} is on the host: {landed.strip()}")


async def mount_workspace(run: Path) -> None:
    """Step 4: the workspace, mounted read-write."""
    # 4. `WorkspaceDir()` mounts the workspace read-write at its own path, as the working
    # directory of the sandbox. The report the tests write there reaches the host during the
    # run: a mount is shared, and what the sandbox changes, the host has. A task has at most one
    # `WorkspaceDir`.
    workspace = run / "workspace"
    tested: Tested = await app.run("run_tests_in_place", project=workspace)
    print(f"step 4: the sandbox works in {tested.working_dir}")
    if tested.working_dir != str(workspace):
        raise SystemExit(f"error: the sandbox works in {tested.working_dir}, not the workspace")
    landed = await asyncio.to_thread(read, workspace / "TESTS.txt")
    if tested.passed or "FAIL calc sub 3 2" not in landed:
        raise SystemExit(f"error: the report of the tests on the host reads {landed!r}")
    print("  the tests fail there: the workspace still has the bug")
    print(f"  {workspace / 'TESTS.txt'} is on the host, written during the run:")
    print("".join(f"    {line}\n" for line in landed.splitlines()), end="")


async def clone(run: Path) -> None:
    """Step 5: a clone of the repository, and its commit brought back as a patch."""
    # 5. `WorkspaceDir(clone=True)` gives the sandbox a private clone of the repository at the
    # same path: it can change and commit what it likes, the repository of the host stays as it
    # was. The task returns its commit as a patch; the host reviews it and applies it with
    # `git am`, if it wants it.
    repo = run / "repo"
    proposal: Proposal = await app.run("propose_fix", repo=repo)
    if not proposal.passed:
        raise SystemExit("error: the tests of the clone fail after the fix")
    print("step 5: the clone is fixed and committed, and its tests pass")
    if proposal.source_writable:
        raise SystemExit("error: the sandbox wrote to the repository of the host")
    print("  /run/sandbox/source, the repository of the host, is read-only in the sandbox")
    history = await asyncio.to_thread(git, repo, "log", "--format=%s")
    if history != "seed\n":
        raise SystemExit(f"error: the commit of the clone reached the host: {history!r}")
    print("  the repository of the host still has one commit, `seed`")
    await asyncio.to_thread(git, repo, "am", "-q", stdin=proposal.patch)
    history = await asyncio.to_thread(git, repo, "log", "--format=%s")
    if history != "fix sub\nseed\n" or FIXED not in await asyncio.to_thread(read, repo / "calc.sh"):
        raise SystemExit(f"error: the patch did not apply on the host: {history!r}")
    print("  the patch applies on the host: `fix sub` on top of `seed`")


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the run
    # under way removes its sandbox on the way out. The directories of the run stay on the host.
    fastsandbox.run(main())
