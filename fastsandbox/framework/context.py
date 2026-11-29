"""What a task run has access to."""

from __future__ import annotations

import asyncio
import inspect
import logging
import uuid
from typing import TYPE_CHECKING, Any, TypeVar

from ..exceptions import TaskError
from ..utils import as_coroutine

if TYPE_CHECKING:
    from collections.abc import Awaitable, Mapping

    from ..blueprint import Lease
    from ..client import Client, Sandbox
    from ..types import ProgressHandler
    from .agents import AgentRunner
    from .applications import FastSandbox
    from .tasks import Task

T = TypeVar("T")

__all__ = ["Context"]


class Context:
    """What a task run has access to.

    It is injected into a task, or a dependency, by annotating a parameter with `Context`.

    Attributes:
        app: The application.
        task: The task being run.
        run_id: The identifier of this run.
        client: The client of the daemon.
        lease: The lease that owns the sandbox of the run: its creation, its report.
        sandbox: The sandbox of the run.
        state: What the lifespan of the application yielded.
        logger: The logger of the task, `fastsandbox.task.<name>`.

    """

    def __init__(
        self,
        app: FastSandbox,
        task: Task,
        client: Client,
        lease: Lease,
        agent: AgentRunner | None,
        state: Mapping[str, Any],
        loop: asyncio.AbstractEventLoop,
        progress: ProgressHandler | None,
    ) -> None:
        self.app = app
        self.task = task
        self.run_id = uuid.uuid4().hex
        self.client = client
        self.lease = lease
        self.sandbox: Sandbox = lease.sandbox
        self.state = state
        self.logger = logging.getLogger(f"fastsandbox.task.{task.name}")
        self._agent = agent
        self._loop = loop
        self._progress = progress

    @property
    def agent(self) -> AgentRunner:
        """The agent of the sandbox, for a task declared with `app.agent`.

        Raises:
            TaskError: When the task has no agent.
        """
        if self._agent is None:
            raise TaskError(f"task {self.task.name} has no agent: declare it with app.agent")
        return self._agent

    def mcp_token(self, server: str) -> str:
        """The token of the MCP server of the host `server` of the task, drawn for this run.

        The server checks it in the `Authorization` header of the requests the agent sends it:
        it is the sandbox's own, so that the server tells this run apart from any other process.

        Raises:
            TaskError: When the task registers no server of the host of that name.
        """
        token = self.lease.mcp_token(server)
        if token is None:
            known = ", ".join(s.name for s in self.task.mcp if s.kind == "host") or "none"
            raise TaskError(
                f"task {self.task.name} has no MCP server of the host named {server!r}: "
                f"its servers of the host are {known}"
            )
        return token

    def log(self, message: str, level: int = logging.INFO) -> None:
        """Logs `message` with the logger of the task."""
        self.logger.log(level, "%s [%s] %s", self.task.name, self.sandbox.name, message)

    async def report_progress(
        self, progress: float, total: float | None = None, message: str | None = None
    ) -> None:
        """Reports the progress of the run to the progress handler of the call."""
        self.logger.debug("progress %s/%s %s", progress, total, message or "")
        if self._progress is not None:
            outcome = self._progress(progress, total, message)
            if inspect.isawaitable(outcome):
                await outcome

    def wait(self, awaitable: Awaitable[T]) -> T:
        """Runs `awaitable` on the event loop from a synchronous task.

        Returns its result, e.g. `ctx.wait(ctx.sandbox.exec("ls"))`.
        """
        future = asyncio.run_coroutine_threadsafe(as_coroutine(awaitable), self._loop)
        return future.result()
