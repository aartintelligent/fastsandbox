"""A sandbox launched from its spec, and the lease that owns it.

`SandboxSpec.launch()` returns a `Launch`: awaited, it gives the `Lease`; used as an async context
manager, it shuts the lease down on the way out, also on an error or a cancellation. The lease
keeps the sandbox running while the program works in it, with the whole client, then
`shutdown()` removes it, its network rules and its keys with it. A launch that fails once the
sandbox exists removes it, unless the spec keeps it (`LaunchError`), and one abandoned on the way
removes it all the same, provided the process lives until then: `docker-sandbox-blueprint`
finishes it in a task of its own. A process killed leaves its sandbox, stopped, with its rules and
its keys.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

from ..client import Sandbox, Session
from ..kits import KitAgent
from ..models import Created, Report
from ..utils import clean_up

if TYPE_CHECKING:
    from collections.abc import Generator
    from types import TracebackType

    from .. import _native
    from ..client import Client
    from ..kits import KitCache, KitPackage
    from .keys import Keys
    from .spec import SandboxSpec

__all__ = ["Launch", "Lease"]


class Lease:
    """A sandbox launched from a spec, running while the lease holds its session.

    Dropped without `shutdown()` or `detach()`, the lease closes its session: the sandbox stops
    about 30 s later and stays, until it is removed.
    """

    def __init__(self, native: _native.Lease, client: Client) -> None:
        self._native = native
        self._client = client

    @property
    def sandbox(self) -> Sandbox:
        """The sandbox: run commands in it, read and write its files, publish a port."""
        return Sandbox(self._native.sandbox, self._client)

    @property
    def created(self) -> Created:
        """The answer of its creation, the credentials the daemon withholds included."""
        return Created.model_validate(self._native.created)

    @property
    def agent(self) -> KitAgent | None:
        """The agent the base kit declares: its program and the options of its sessions."""
        native = self._native.agent
        return KitAgent(native) if native is not None else None

    @property
    def report(self) -> Report:
        """What the launch did, which never holds the value of a key or of a token."""
        return Report.model_validate(self._native.report)

    @property
    def held(self) -> bool:
        """Whether the lease still owns the sandbox: neither shut down nor detached."""
        return self._native.held

    def mcp_token(self, server: str) -> str | None:
        """The token of the MCP server of the host named `server`, drawn at launch.

        The server checks it in the `Authorization` header of the requests the agent sends it;
        it is the sandbox's own. `None` for a server the spec does not register.
        """
        return self._native.mcp_token(server)

    async def shutdown(self) -> None:
        """Closes the session and removes the sandbox, its network rules and its keys with it.

        The sandbox removed is the one the launch created, never another one given the same
        name since.

        Raises:
            RuntimeError: When the lease was shut down or detached already.
            SandboxError: When the daemon cannot remove the sandbox, which then stays.
        """
        await self._native.shutdown()

    def detach(self) -> tuple[Sandbox, Session]:
        """Gives the sandbox and its session to the program, which keeps the sandbox.

        The sandbox runs while the session is held, and the program removes it.

        Raises:
            RuntimeError: When the lease was shut down or detached already.
        """
        sandbox, session = self._native.detach()
        return Sandbox(sandbox, self._client), Session(session)

    def __repr__(self) -> str:
        return f"Lease(sandbox={self.sandbox.name!r}, held={self.held})"


async def _shut_down(lease: Lease) -> None:
    """Shuts `lease` down; one already shut down or detached is no failure."""
    with contextlib.suppress(RuntimeError):
        await lease.shutdown()


class Launch:
    """A sandbox being launched from its spec.

    Await it for its `Lease`, or use it as an async context manager that shuts the lease down on
    exit, unless it was detached.

    Attributes:
        spec: The spec the sandbox is launched from.
        name: The name of the sandbox: the one given to the launch, or a unique one.
    """

    def __init__(
        self,
        spec: SandboxSpec,
        client: Client,
        name: str,
        keys: Keys,
        cache: KitCache | None,
        package: KitPackage | None = None,
    ) -> None:
        self.spec = spec
        self.name = name
        self._client = client
        self._keys = keys
        self._cache = cache
        self._package = package
        self._lease: Lease | None = None

    async def _launch(self) -> Lease:
        """Launches the sandbox, on the package given if there is one."""
        if self._package is not None:
            native = await self.spec.native.launch_package(
                self._client.native, self.name, self._keys.native, self._package.native
            )
        else:
            cache = self._cache.native if self._cache is not None else None
            native = await self.spec.native.launch(
                self._client.native, self.name, self._keys.native, cache
            )
        self._lease = Lease(native, self._client)
        return self._lease

    def __await__(self) -> Generator[Any, None, Lease]:
        return self._launch().__await__()

    async def __aenter__(self) -> Lease:
        return await self._launch()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        lease, self._lease = self._lease, None
        if lease is not None and lease.held:
            # An error of the block goes on as it is: a removal that fails too is noted on it
            # and logged, so that the sandbox it may leave is known.
            what = f"the removal of sandbox {lease.sandbox.name} (id {lease.created.id})"
            await clean_up(_shut_down(lease), exc, what)
