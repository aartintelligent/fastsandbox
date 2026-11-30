"""The project the unattended agents work on: a small calculator whose test suite fails.

`common/task/` holds its files; `write_project` writes them on the host, twice, for a run: the
project the agent changes, mounted as the workspace of the sandbox, and a pristine copy mounted
read-only, which the example compares with afterwards. Plain file copies, no use of the library.
"""

from __future__ import annotations

import shutil
from pathlib import Path

__all__ = ["DEFAULT_PROMPT", "RUNS", "TASK", "task_files", "write_project"]

TASK = Path(__file__).parent / "task"
"""The default task: a calculator in POSIX shell whose `sub` operation adds."""

EXECUTABLES = frozenset({"calc.sh", "test.sh"})
"""The files of the task written executable on the host."""

RUNS = Path(__file__).resolve().parents[1] / "target" / "automation"
"""Where the task of each run is written on the host: `examples/target/automation/<run>/`.

`target/` is ignored by Git; the task of a run stays there after it, as the agent left it.
"""

DEFAULT_PROMPT = (
    "The test suite of this project fails: run `sh test.sh` to see it. Fix the bug in calc.sh "
    "so that every test passes, without changing test.sh. Then run `sh test.sh` again to "
    "confirm, and summarize the fix in one sentence."
)
"""The task given to the agent when the command line gives none."""


def task_files() -> dict[str, str]:
    """The files of the default task, by name, as text: for a program that writes them itself."""
    return {
        source.name: source.read_text(encoding="utf-8")
        for source in sorted(TASK.iterdir())
        if source.is_file()
    }


def write_project(run: str) -> tuple[str, str]:
    """Writes the default task twice for the run `run`, under `RUNS`: the project, and its copy.

    The project is the workspace the agent changes; the copy, mounted read-only, is what the
    program compares with afterwards, which the agent cannot alter.

    Returns:
        The real paths of the project and of its copy.
    """
    return write_task(RUNS / run / "calc"), write_task(RUNS / run / "calc.orig")


def write_task(dir: Path) -> str:
    """Writes the default task into the host directory `dir`, created when missing.

    Returns:
        The real path of `dir`, as a workspace must be given: it is mounted at
        that path, and a `..` or a symbolic link in it names nothing inside
        the sandbox.
    """
    dir.mkdir(parents=True, exist_ok=True)
    for source in sorted(TASK.iterdir()):
        if not source.is_file():
            continue
        target = dir / source.name
        shutil.copyfile(source, target)
        target.chmod(0o755 if source.name in EXECUTABLES else 0o644)
    return str(dir.resolve())
