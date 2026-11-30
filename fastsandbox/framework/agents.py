"""How a task runs its coding agent: one prompt unattended, or an interactive session.

The agents `sbx` knows and their profiles come from `docker-sandbox-kit` (`fastsandbox.Agent`):
the keys each takes, the variables it reads in clear, and the command of one run without a
terminal, built on the program and the options its kit declares (`KitAgent`).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict

from ..exceptions import SandboxTimeoutError, TaskError
from ..kits import Agent
from ..models import AttachSpec
from ..utils import parse_timeout

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping
    from datetime import timedelta

    from ..client import Interactive, Sandbox
    from ..kits import Headless, KitAgent

__all__ = ["AgentRun", "AgentRunner"]


def coding_agent(name: Agent | str) -> Agent:
    """The coding agent named `name`: an agent `sbx` knows, other than `shell`.

    Raises:
        TaskError: When `sbx` knows no such agent, or for `shell`, which runs no prompt.
    """
    agent = Agent(name) if name in set(Agent) else None
    if agent is None or agent is Agent.SHELL:
        known = ", ".join(agent.value for agent in Agent if agent is not Agent.SHELL)
        raise TaskError(f"unknown agent {str(name)!r}: expected one of {known}")
    return agent


class AgentRun(BaseModel):
    """The outcome of one unattended agent run.

    Attributes:
        exit_code: Exit code of the agent.
        stdout: What it wrote on its standard output.
        stderr: What it wrote on its standard error.
        events: The JSON lines of `stdout`, for agents that report JSON lines.
    """

    model_config = ConfigDict(frozen=True)

    exit_code: int
    stdout: str = ""
    stderr: str = ""
    events: list[Any] = []

    @property
    def ok(self) -> bool:
        """Whether the agent exited with code 0."""
        return self.exit_code == 0


def _json_lines(text: str) -> list[Any]:
    """The JSON values of the lines of `text`, other lines skipped."""
    events = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(("{", "[")):
            with contextlib.suppress(ValueError):
                events.append(json.loads(line))
    return events


class AgentRunner:
    """Runs the agent of the sandbox of a task: one prompt unattended, or an interactive session.

    Attributes:
        sandbox: The sandbox of the task.
        agent: The agent, e.g. `Agent.CLAUDE`.
        kit_agent: The agent its kit declares: its program and the options of its sessions.
    """

    def __init__(self, sandbox: Sandbox, agent: Agent, kit_agent: KitAgent) -> None:
        self.sandbox = sandbox
        self.agent = agent
        self.kit_agent = kit_agent

    @property
    def name(self) -> str:
        """The name of the agent, e.g. `claude`."""
        return self.agent.value

    def command(self, prompt: str) -> list[str]:
        """The command that runs the agent unattended on `prompt`.

        Raises:
            TaskError: When the kit declares no program to run the agent unattended.
        """
        return list(self._headless(prompt).command)

    async def prompt(
        self,
        prompt: str,
        *,
        timeout: float | str | timedelta | None = None,
        working_dir: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> AgentRun:
        """Runs the agent once on `prompt`, without a terminal, and waits for it.

        Args:
            prompt: The task for the agent.
            timeout: Deadline of the wait for the run; none by default. It ends the wait, not
                the agent, which goes on until it ends or its sandbox is removed.
            working_dir: Working directory; the sandbox's by default.
            env: Additional environment variables, in clear in the sandbox.

        Raises:
            SandboxTimeoutError: When the run does not end in time, its `operation` then
                `agent run`; or when its exit code does not come within 10 s of the end of its
                output, `execution exit`.
            TaskError: When the kit declares no program to run the agent unattended.
        """
        headless = self._headless(prompt)
        spec = AttachSpec(
            cmd=list(headless.command),
            working_dir=working_dir,
            env={**self._forwarded(), **(env or {})},
        )
        seconds = parse_timeout(timeout)
        session = await self.sandbox.attach(spec)
        try:
            async with asyncio.timeout(seconds) as deadline:
                output = await session.collect(b"")
        except TimeoutError:
            # Only the deadline of the prompt is its own: the wait for the exit code once the
            # output ends has its own deadline, and its error goes on as it is.
            if not deadline.expired():
                raise
            raise SandboxTimeoutError(
                f"agent {self.name} ran over {seconds}s", operation="agent run", after=seconds
            ) from None
        stdout = output.stdout.decode(errors="replace")
        return AgentRun(
            exit_code=output.exit_code,
            stdout=stdout,
            stderr=output.stderr.decode(errors="replace"),
            events=_json_lines(stdout) if headless.output == "jsonl" else [],
        )

    async def stream(self, prompt: str, *, working_dir: str | None = None) -> AsyncIterator[Any]:
        """Runs the agent once on `prompt`, yielding what it reports.

        Parsed JSON lines for agents that report JSON lines, text lines otherwise. It has no
        deadline of its own: the timeout of the task bounds it, when the task has one. Leaving
        the loop early stops the reading, not the agent, which stops when its sandbox is removed.

        Raises:
            TaskError: When the kit declares no program to run the agent unattended.
        """
        headless = self._headless(prompt)
        spec = AttachSpec(
            cmd=list(headless.command), working_dir=working_dir, env=self._forwarded()
        )
        session = await self.sandbox.attach(spec)
        buffer = ""
        async for chunk in session:
            if chunk.stream != "stdout":
                continue
            buffer += chunk.text
            *lines, buffer = buffer.split("\n")
            for line in lines:
                yield _line(line, headless)
        if buffer:
            yield _line(buffer, headless)

    async def session(
        self, *args: str, tty: bool = True, size: tuple[int, int] | None = None
    ) -> Interactive:
        """Starts an interactive session with the agent, as `sbx run` does."""
        return await self.sandbox.agent_session(list(args), tty=tty, size=size)

    def _headless(self, prompt: str) -> Headless:
        """How the agent runs `prompt` unattended, as its profile and its kit say."""
        headless = self.agent.headless(self.kit_agent, prompt)
        if headless is None:
            raise TaskError(f"the kit of {self.name} declares no program to run it unattended")
        return headless

    def _forwarded(self) -> dict[str, str]:
        """The variables the agent reads in clear that the environment sets."""
        return {name: value for name in self.agent.forwarded_env if (value := os.environ.get(name))}


def _line(line: str, headless: Headless) -> Any:
    """A line of output of `headless`, parsed when the agent reports JSON lines."""
    if headless.output == "jsonl":
        with contextlib.suppress(ValueError):
            return json.loads(line)
    return line
