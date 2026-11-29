"""API keys a sandbox uses without holding them: a placeholder in the sandbox, the key in its place.

The credential a kit declares for its agent (`anthropic` for the `claude` kit) is injected with
the value the daemon holds for its service when the daemon authorizes it, and a value pushed for
that service is withheld with it otherwise. A `ProxiedKey` gives the agent a key of the program's
own instead, without depending on that authorization: the sandbox is created with a placeholder
in the variable the agent reads its key from (`CreateRequest.with_proxied_key`), and the proxy
writes the key in place of the placeholder in the requests to the hosts of the key
(`Sandbox.push_proxied_keys`). The key itself stays in the native extension and only travels
over the socket, to the daemon.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .. import _native
from ..utils import secret_value

if TYPE_CHECKING:
    from collections.abc import Iterable

    from pydantic import SecretStr

    from ..kits import KitPackage

__all__ = ["ProxiedKey"]


class ProxiedKey:
    """An API key the proxy of a sandbox writes in place of its placeholder.

    The key is written in the requests to its hosts only, whatever the network rules of the
    sandbox allow; the agent sends the content of its variable in a header, as an API client
    does with a key. Its value is never read back.
    """

    def __init__(self, env: str, hosts: Iterable[str], value: str | SecretStr) -> None:
        """The key `value`, read by the agent from the variable `env`, for `hosts`.

        Its placeholder is generated, under the prefix the crate gives every placeholder.
        `value` may be a `pydantic.SecretStr`, passed on without being exposed in between.

        Raises:
            InvalidRequestError: For a variable that is not one, or no host.
        """
        self._native = _native.ProxiedKey(env, list(hosts), secret_value(value))

    @classmethod
    def for_service(
        cls, package: KitPackage, service: str, env: str, value: str | SecretStr
    ) -> ProxiedKey:
        """The key of the service `service`, for the hosts the kits of `package` inject it into.

        For `anthropic` and the `claude` kit, `api.anthropic.com`.

        Raises:
            InvalidRequestError: When no kit of the package declares the service, or for a
                variable that is not one.
        """
        key = cls.__new__(cls)
        key._native = _native.ProxiedKey.for_service(
            package.native, service, env, secret_value(value)
        )
        return key

    @property
    def native(self) -> _native.ProxiedKey:
        """The handle of the native extension."""
        return self._native

    @property
    def env(self) -> str:
        """The variable of the sandbox holding the placeholder."""
        return self._native.env

    @property
    def hosts(self) -> list[str]:
        """The hosts the key is written for."""
        return self._native.hosts

    @property
    def placeholder(self) -> str:
        """What the sandbox holds in place of the key."""
        return self._native.placeholder

    def __repr__(self) -> str:
        return f"ProxiedKey(env={self.env!r}, hosts={self.hosts!r})"
