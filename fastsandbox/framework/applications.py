"""FastSandbox: a declarative framework for tasks that run in sandboxes.

An application declares tasks with decorators; each call of a task runs in a
throw-away sandbox, launched from the spec its task and its inputs describe
(`docker-sandbox-blueprint`): its kit, network rules, keys and host paths,
kept running while the task runs, and removed afterwards, on an error or a
cancellation too, unless the task keeps it. The task itself runs on the host.
The
signature of the task drives the rest: parameters
are validated by Pydantic from their type hints, a `Context` (or a `Sandbox`,
a `Client`, an `AgentRunner`) is injected by annotation, `Depends` resolves
dependencies, and `Annotated` markers mount or upload host directories.

Example:
    >>> app = FastSandbox("ci")
    >>>
    >>> @app.task(kit="shell", network=Network.allow("pypi.org"), timeout="10m")
    ... async def run_tests(ctx: Context, repo: Annotated[Path, Uploaded("/work")]) -> bool:
    ...     return (await ctx.sandbox.exec("cd /work && make test")).ok
    >>>
    >>> await app.run("run_tests", repo=".")
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import inspect
import logging
import re
import sys
from typing import TYPE_CHECKING, Any, get_type_hints, overload

from pydantic import TypeAdapter

from ..client import Client, connect
from ..exceptions import SandboxTimeoutError, TaskError
from ..kits import Agent, Kit, KitCache, KitPackage, McpServer
from ..utils import PerLoop, as_coroutine, clean_up, parse_timeout, unique_name
from .agents import AgentRunner, coding_agent
from .context import Context
from .dependencies.utils import get_input_model, get_parameters, inject
from .network import Network
from .runs import report_network, report_withheld, run_sandbox, upload
from .tasks import Task

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
    from datetime import timedelta

    from ..types import Lifespan, ProgressHandler


__all__ = ["FastSandbox", "run"]


class FastSandbox:
    """An application of tasks that run in sandboxes.

    Run its tasks with `await app.run(name, **arguments)`, from synchronous code
    with `app.run_sync`, or from the command line with `fastsandbox run`. Use
    it as an async context manager to run several tasks with one client and one
    lifespan; otherwise each run opens its own.

    Attributes:
        name: The name of the application, the prefix of its sandboxes.
        tasks: The tasks it declares, by name.
        state: What its lifespan yielded, while the application is entered
            (`Context.state` in its tasks); empty otherwise.
    """

    def __init__(
        self,
        name: str = "fastsandbox",
        *,
        lifespan: Lifespan | None = None,
        kit: Kit | KitPackage | str = "shell",
        kits: KitCache | None = None,
        client: Client | None = None,
        socket: str | None = None,
        max_concurrency: int | None = None,
    ) -> None:
        """An application.

        Args:
            name: The name of the application, the prefix of its sandboxes.
            lifespan: Run around the life of the application; what it yields
                is `Context.state`.
            kit: The kit of tasks that do not name one.
            kits: The kit cache; the one of the process otherwise (`KitCache.default()`),
                which forges kits without the `sbx` CLI and keeps them in memory.
            client: A client to use instead of connecting.
            socket: The socket to connect to, when `client` is not given.
            max_concurrency: How many runs may hold a sandbox at once.
        """
        self.name = name
        self.tasks: dict[str, Task] = {}
        self.state: Mapping[str, Any] = {}
        self._lifespan = lifespan
        self._kit = kit
        self._kits = kits
        self._client = client
        self._socket = socket
        self._semaphore = _limit(max_concurrency)
        self._stack: contextlib.AsyncExitStack | None = None
        self._active: Client | None = None

    # Declaration.

    @overload
    def task(self, fn: Callable[..., Any], /) -> Task: ...

    @overload
    def task(
        self,
        fn: None = None,
        *,
        name: str | None = None,
        kit: Kit | KitPackage | str | None = None,
        network: Network | None = None,
        timeout: float | str | timedelta | None = None,
        env: Mapping[str, str] | None = None,
        cpus: int | None = None,
        memory: str | None = None,
        keep: bool = False,
        description: str | None = None,
        max_concurrency: int | None = None,
    ) -> Callable[[Callable[..., Any]], Task]: ...

    def task(
        self,
        fn: Callable[..., Any] | None = None,
        *,
        name: str | None = None,
        kit: Kit | KitPackage | str | None = None,
        network: Network | None = None,
        timeout: float | str | timedelta | None = None,
        env: Mapping[str, str] | None = None,
        cpus: int | None = None,
        memory: str | None = None,
        keep: bool = False,
        description: str | None = None,
        max_concurrency: int | None = None,
    ) -> Task | Callable[[Callable[..., Any]], Task]:
        """Declares a task; use it as `@app.task` or `@app.task(...)`.

        Args:
            fn: The function, when used without arguments.
            name: The name of the task; the name of the function by default.
            kit: The kit of its sandbox; the kit of the application by default.
            network: The network rules of its sandbox.
            timeout: The deadline of a run: seconds, a `timedelta` or e.g. `"10m"`.
            env: Environment variables of its sandbox.
            cpus: Number of virtual CPUs.
            memory: Memory limit, e.g. `4g`.
            keep: Keeps the sandbox after the run, or after a launch that failed once it
                existed, for debugging.
            description: Its documentation; the docstring by default.
            max_concurrency: How many runs of this task may run at once.
        """
        localns = sys._getframe(1).f_locals

        def register(fn: Callable[..., Any]) -> Task:
            return self._register(
                fn,
                localns=localns,
                name=name,
                kit=kit,
                network=network,
                timeout=timeout,
                env=env,
                cpus=cpus,
                memory=memory,
                keep=keep,
                description=description,
                max_concurrency=max_concurrency,
                agent=None,
                mcp=(),
            )

        return register(fn) if fn is not None else register

    def agent(
        self,
        agent: Agent | str,
        *,
        name: str | None = None,
        kit: Kit | KitPackage | str | None = None,
        network: Network | None = None,
        mcp: Sequence[McpServer] = (),
        timeout: float | str | timedelta | None = None,
        env: Mapping[str, str] | None = None,
        cpus: int | None = None,
        memory: str | None = None,
        keep: bool = False,
        description: str | None = None,
        max_concurrency: int | None = None,
    ) -> Callable[[Callable[..., Any]], Task]:
        """Declares a task whose sandbox runs a coding agent, reached with `ctx.agent`.

        `agent` is one of `claude`, `codex`, `copilot`, `cursor`, `devin`, `docker-agent`,
        `droid`, `kiro` or `opencode`.

        The keys of the agent are read from the environment (e.g. `ANTHROPIC_API_KEY`), as its
        profile names them (`Agent.keys`), and given to the proxy of its sandbox only: the
        sandbox holds a placeholder. They are given whatever the kit: the agent's own, composed
        or not, an image, a package or a kit the CLI compiles; a key whose service no kit of the
        sandbox declares is left out. When none is set, the credential the daemon holds for the
        kit applies, a Claude subscription for instance. `kiro` has no service in `sbx`: the
        variables it reads in clear (`Agent.forwarded_env`, `KIRO_API_KEY`) are given to its
        sandbox as they are, and visible inside it.

        Args:
            agent: The agent.
            name: The name of the task; the name of the function by default.
            kit: The kit, the agent's own by default, e.g. composed with mixins.
            network: The network rules of its sandbox.
            mcp: MCP servers registered in the agent, for `claude`, `copilot` and
                `opencode`; the token of a server of the host is drawn for each run, and
                `ctx.mcp_token(name)` gives it to the task.
            timeout: The deadline of a run.
            env: Environment variables of its sandbox.
            cpus: Number of virtual CPUs.
            memory: Memory limit, e.g. `4g`.
            keep: Keeps the sandbox after the run, or after a launch that failed once it
                existed, for debugging.
            description: Its documentation; the docstring by default.
            max_concurrency: How many runs of this task may run at once.

        Raises:
            TaskError: When `agent` is not one of the agents above.
        """
        coding = coding_agent(agent)
        localns = sys._getframe(1).f_locals

        def register(fn: Callable[..., Any]) -> Task:
            return self._register(
                fn,
                localns=localns,
                name=name,
                kit=kit if kit is not None else Kit(base=coding.value),
                network=network,
                timeout=timeout,
                env=env,
                cpus=cpus,
                memory=memory,
                keep=keep,
                description=description,
                max_concurrency=max_concurrency,
                agent=coding,
                mcp=tuple(mcp),
            )

        return register

    def _register(
        self,
        fn: Callable[..., Any],
        *,
        localns: Mapping[str, Any],
        name: str | None,
        kit: Kit | KitPackage | str | None,
        network: Network | None,
        timeout: float | str | timedelta | None,
        env: Mapping[str, str] | None,
        cpus: int | None,
        memory: str | None,
        keep: bool,
        description: str | None,
        max_concurrency: int | None,
        agent: Agent | None,
        mcp: tuple[McpServer, ...],
    ) -> Task:
        """Builds and registers a task."""
        task_name = name or fn.__name__
        if task_name in self.tasks:
            raise TaskError(f"a task named {task_name!r} is already declared")
        parameters = get_parameters(fn, localns)
        hints = get_type_hints(fn, localns=dict(localns), include_extras=True)
        returned = hints.get("return", inspect.Signature.empty)
        output = (
            None
            if returned in (inspect.Signature.empty, None, type(None))
            else TypeAdapter(returned)
        )
        task = Task(
            app=self,
            name=task_name,
            fn=fn,
            description=description or inspect.getdoc(fn) or "",
            kit=kit if kit is not None else self._kit,
            network=network or Network(),
            timeout=parse_timeout(timeout),
            env=dict(env or {}),
            cpus=cpus,
            memory=memory,
            keep=keep,
            agent=agent,
            mcp=mcp,
            parameters=parameters,
            input_model=get_input_model(task_name, fn, parameters),
            output=output,
            semaphore=_limit(max_concurrency),
        )
        self.tasks[task_name] = task
        return task

    # Life cycle.

    async def _open(self, stack: contextlib.AsyncExitStack) -> tuple[Client, Mapping[str, Any]]:
        """Connects (unless a client was given) and enters the lifespan on `stack`."""
        client = self._client or await connect(self._socket)
        if self._kits is not None:
            client = Client(client.native, kits=self._kits)
        state: Mapping[str, Any] = {}
        if self._lifespan is not None:
            yielded = await stack.enter_async_context(self._lifespan(self))
            state = dict(yielded) if yielded is not None else {}
        return client, state

    async def __aenter__(self) -> FastSandbox:
        if self._stack is not None:
            raise TaskError(f"application {self.name} is already started")
        stack = contextlib.AsyncExitStack()
        try:
            client, state = await self._open(stack)
        except BaseException:
            await stack.aclose()
            raise
        self._stack, self._active, self.state = stack, client, state
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        stack, self._stack, self._active, self.state = self._stack, None, None, {}
        if stack is not None:
            await stack.aclose()

    @contextlib.asynccontextmanager
    async def _session(self) -> AsyncIterator[tuple[Client, Mapping[str, Any]]]:
        """The client and lifespan state of a run.

        Those of the started application, or ones opened for this run alone.
        """
        if self._active is not None:
            yield self._active, self.state
            return
        async with contextlib.AsyncExitStack() as stack:
            yield await self._open(stack)

    # Running.

    def get_task(self, task: str | Task) -> Task:
        """The task `task`.

        Raises:
            TaskError: When the application has no such task.
        """
        if isinstance(task, Task):
            return task
        try:
            return self.tasks[task]
        except KeyError:
            known = ", ".join(sorted(self.tasks)) or "none"
            raise TaskError(f"unknown task {task!r}: the tasks are {known}") from None

    async def run(
        self, task: str | Task, /, *, on_progress: ProgressHandler | None = None, **arguments: Any
    ) -> Any:
        """Runs a task in a throw-away sandbox and returns its validated result.

        Args:
            task: The task, or its name.
            on_progress: Receives what the task reports with
                `Context.report_progress`.
            **arguments: The inputs of the task, validated by its signature.

        An error of the task goes on as it is, the timeout of a command or of an agent run
        included; when the removal of the sandbox fails after it, that failure is noted on it.

        Raises:
            TaskError: When the application has no such task.
            pydantic.ValidationError: When the inputs or the result do not
                match the signature of the task.
            InvalidSpecError: When the sandbox of the run breaks a rule of a spec: a host of its
                network rules that is not a host pattern, a mount without a workspace.
            InvalidKitError: When its kit is not named as the `sbx` CLI names one.
            KitForgeError: When its kit is one only the `sbx` CLI builds, and the kit cache
                forges.
            LaunchError: When the launch fails once the sandbox exists, a rule the daemon
                refuses for instance; its `step` says where.
            SandboxTimeoutError: When the run goes over the timeout of the task.
        """
        task = self.get_task(task)
        inputs = task.input_model.model_validate(arguments)
        values = {name: getattr(inputs, name) for name in type(inputs).model_fields}
        async with contextlib.AsyncExitStack() as limits:
            for semaphore in (self._semaphore, task.semaphore):
                if semaphore is not None:
                    await limits.enter_async_context(semaphore.get())
            async with self._session() as (client, state):
                result = await self._run_in_sandbox(client, state, task, values, on_progress)
        return task.output.validate_python(result) if task.output is not None else result

    def run_sync(self, task: str | Task, /, **arguments: Any) -> Any:
        """Runs a task from synchronous code (see `run`)."""
        return asyncio.run(self.run(task, **arguments))

    async def _run_in_sandbox(
        self,
        client: Client,
        state: Mapping[str, Any],
        task: Task,
        values: dict[str, Any],
        on_progress: ProgressHandler | None,
    ) -> Any:
        """Launches the sandbox of a run from its spec, runs the task in it, then removes it.

        A launch cancelled on the way removes the sandbox it created, provided the process lives
        until the crate has done so; a task that keeps its sandbox detaches it, and it stays.
        """
        prepared = await run_sandbox(client, task, values)
        name = unique_name(_slug(f"{self.name}-{task.name}"))
        if prepared.package is not None:
            launch = prepared.spec.launch_package(
                client, name, prepared.keys, package=prepared.package
            )
        else:
            launch = prepared.spec.launch(client, name, prepared.keys, cache=client.kits)
        lease = await launch
        error: BaseException | None = None
        try:
            report_withheld(task, lease.sandbox, lease.report.withheld)
            report_network(task, lease.sandbox, lease.report.network.warning)
            await upload(lease.sandbox, prepared.uploads)
            agent = None
            if task.agent is not None:
                kit_agent = lease.agent
                if kit_agent is None:
                    raise TaskError(f"the kit of task {task.name} describes no agent")
                agent = AgentRunner(lease.sandbox, task.agent, kit_agent)
            context = Context(
                self,
                task,
                client,
                lease,
                agent,
                state,
                asyncio.get_running_loop(),
                on_progress,
            )
            return await self._call(task, context, values)
        except BaseException as raised:
            error = raised
            raise
        finally:
            if task.keep:
                _, session = lease.detach()
                session.release()
            else:
                # The error of the run goes on as it is, and the result of a run that ended well
                # is kept: a removal that fails is noted on the error and logged on the logger
                # of the task, so that the sandbox it may leave is known.
                await clean_up(
                    lease.shutdown(),
                    error,
                    f"the removal of sandbox {lease.sandbox.name} (id {lease.created.id})",
                    logger=logging.getLogger(f"fastsandbox.task.{task.name}"),
                    raise_after_success=False,
                )

    async def _call(self, task: Task, context: Context, values: dict[str, Any]) -> Any:
        """Resolves the injected parameters and calls the task function."""
        async with contextlib.AsyncExitStack() as stack:
            cache: dict[Callable[..., Any], Any] = {}
            arguments = {}
            for parameter in task.parameters:
                if parameter.kind == "input":
                    arguments[parameter.name] = values[parameter.name]
                else:
                    arguments[parameter.name] = await inject(parameter, context, stack, cache)
            deadline = asyncio.timeout(task.timeout)
            try:
                async with deadline:
                    if inspect.iscoroutinefunction(task.fn):
                        return await task.fn(**arguments)
                    return await asyncio.to_thread(functools.partial(task.fn, **arguments))
            except TimeoutError:
                # Only the deadline of the task is reported as such: the timeout of a command or
                # of an agent run, or any `TimeoutError` of the task itself, goes on as it is.
                if not deadline.expired():
                    raise
                raise SandboxTimeoutError(
                    f"task {task.name} ran over {task.timeout}s",
                    operation="task run",
                    after=task.timeout,
                ) from None

    def __repr__(self) -> str:
        return f"FastSandbox(name={self.name!r}, tasks={sorted(self.tasks)!r})"


def _limit(max_concurrency: int | None) -> PerLoop[asyncio.Semaphore] | None:
    """The bound of `max_concurrency` runs at once, if any, a semaphore per event loop."""
    if not max_concurrency:
        return None
    return PerLoop(functools.partial(asyncio.Semaphore, max_concurrency))


def _slug(text: str) -> str:
    """`text` as a sandbox name prefix: lowercase letters, digits and dashes."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "task"


def run[T](target: Task | Awaitable[T], /, **arguments: Any) -> Any:
    """Runs a task, or any awaitable, from synchronous code.

    For a script, a notebook cell or a test.

    Example:
        >>> fastsandbox.run(run_tests, repo=".")
        >>> fastsandbox.run(main())

    """
    if isinstance(target, Task):
        return target.app.run_sync(target, **arguments)
    return asyncio.run(as_coroutine(target))
