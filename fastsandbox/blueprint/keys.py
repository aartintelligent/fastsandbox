"""The API keys of a sandbox: where each goes, written in its spec, and their values at launch.

A `KeySpec` names the variable an agent reads its key from and the hosts the proxy writes the key
for: those the kits of the sandbox declare for a service (`anthropic` for the `claude` kit), or
hosts written out. It becomes a `ProxiedKey`: the sandbox holds a placeholder, and the key itself
only travels over the socket. The spec never holds the value: `Keys` carries it to the launch, so
that one spec serves every sandbox of a job and holds nothing secret.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from .. import _native
from ..utils import secret_value

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from pydantic import SecretStr

    from .spec import SandboxSpec

__all__ = ["KeySpec", "Keys"]


@dataclass(frozen=True)
class KeySpec:
    """Where an API key goes: the variable the agent reads it from, and the hosts it is written for.

    Its JSON form is `{"env", "service"}` or `{"env", "hosts"}`, with `"optional": true` for an
    optional key. An optional key may be given no value at launch, and one of a service no kit of
    the sandbox declares is then left out rather than refused: the report of the launch names the
    keys left out, never their value.

    Attributes:
        env: The variable of the sandbox holding the placeholder of the key.
        service: The service of the kits the key is written for, if it is one.
        hosts: The hosts the key is written for, when they are written out.
        is_optional: Whether the key is left out when it has no value or no kit declares its
            service, instead of failing the launch.
    """

    env: str
    service: str | None = None
    hosts: tuple[str, ...] = ()
    is_optional: bool = False

    @classmethod
    def for_service(cls, env: str, service: str) -> KeySpec:
        """The key of the service `service`, read by the agent from the variable `env`.

        It is written for the hosts the kits of the sandbox inject the key of that service into.
        """
        return cls(env=env, service=service)

    @classmethod
    def for_hosts(cls, env: str, hosts: Iterable[str]) -> KeySpec:
        """The key read by the agent from the variable `env`, for `hosts`."""
        return cls(env=env, hosts=tuple(hosts))

    @classmethod
    def from_json(cls, form: Mapping[str, Any]) -> KeySpec:
        """The key of its JSON form."""
        return cls(
            env=form["env"],
            service=form.get("service"),
            hosts=tuple(form.get("hosts", ())),
            is_optional=bool(form.get("optional", False)),
        )

    def optional(self) -> KeySpec:
        """The key, left out when it is given no value or no kit declares its service."""
        return replace(self, is_optional=True)

    def to_json(self) -> dict[str, Any]:
        """The JSON form of the key, as a spec holds it."""
        form: dict[str, Any] = {"env": self.env}
        if self.service is not None:
            form["service"] = self.service
        else:
            form["hosts"] = list(self.hosts)
        if self.is_optional:
            form["optional"] = True
        return form


class Keys:
    """The values of the API keys of a launch, by the variable of their `KeySpec`.

    The values stay in the native extension: `envs` names the variables given one, and no
    method reads a value back.
    """

    def __init__(self, values: Mapping[str, str | SecretStr] | None = None) -> None:
        """The values `values`, by variable, each as text or a `pydantic.SecretStr`."""
        self._native = _native.Keys(
            {env: secret_value(value) for env, value in (values or {}).items()}
        )

    @classmethod
    def from_env(cls, spec: SandboxSpec) -> Keys:
        """The values the environment of the process holds for the keys of `spec`.

        Each is read from the variable of its key; a variable unset or empty gives no value,
        which an optional key does without.
        """
        keys = cls.__new__(cls)
        keys._native = _native.Keys.from_env(spec.native)
        return keys

    @property
    def native(self) -> _native.Keys:
        """The handle of the native extension."""
        return self._native

    @property
    def envs(self) -> list[str]:
        """The variables given a value."""
        return self._native.envs

    def with_key(self, env: str, value: str | SecretStr) -> Keys:
        """The values, with `value` given to the key read from the variable `env`."""
        keys = type(self).__new__(type(self))
        keys._native = self._native.with_key(env, secret_value(value))
        return keys

    def __repr__(self) -> str:
        return f"Keys(envs={self.envs!r})"
