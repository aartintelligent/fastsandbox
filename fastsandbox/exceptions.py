"""The exceptions of fastsandbox.

Every failure of the daemon, of the library and of the framework derives from
`SandboxError`. The native extension builds them by class name with the message
of `docker-sandbox` and its details as keyword arguments, so they carry typed
attributes and can be caught without importing the extension.

Some classes also derive from the matching built-in exception
(`ConnectionError`, `TimeoutError`, `ValueError`, `OSError`), so that generic
handlers keep working.

A misuse of the API raises a built-in exception, not a `SandboxError`:
`RuntimeError` for the standard input of an interactive session, a tunnel or a
lease used once it is closed, shut down or detached; `ValueError` for an
argument that is not one (a duration, a mixin form, an MCP server description);
`IndexError` for an image a kit package does not have
(`KitPackage.image_archive`).
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "ApiError",
    "ArchiveError",
    "CommandFailedError",
    "ConflictError",
    "DaemonUnavailableError",
    "HostFileError",
    "InvalidHostPatternError",
    "InvalidInputError",
    "InvalidKitError",
    "InvalidRequestError",
    "InvalidSpecError",
    "KitCompileError",
    "KitForgeError",
    "KitPackageError",
    "LaunchError",
    "NotFoundError",
    "OperationFailedError",
    "ProtocolError",
    "SandboxError",
    "SandboxTimeoutError",
    "TaskError",
    "UnsupportedVersionError",
]


class SandboxError(Exception):
    """Base of every fastsandbox error.

    Attributes:
        message: The message of the error.
        operation: The operation that failed, e.g. `sandbox start`, when known.
        transient: Whether retrying the same call may succeed (a timeout, a
            dropped connection, a 5xx answer of the daemon).
    """

    def __init__(
        self,
        message: str,
        *,
        operation: str | None = None,
        transient: bool = False,
        **details: Any,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.operation = operation
        self.transient = transient
        for name, value in details.items():
            setattr(self, name, value)


class DaemonUnavailableError(SandboxError, ConnectionError):
    """The daemon cannot be reached.

    No socket, a refused connection, a broken HTTP exchange or interactive connection.

    Attributes:
        path: The socket path that could not be connected to, when known.

    """

    path: str | None = None


class SandboxTimeoutError(SandboxError, TimeoutError):
    """An operation got no outcome in time.

    Attributes:
        after: How long it waited, in seconds.
    """

    after: float | None = None


class ApiError(SandboxError):
    """The daemon answered with an error status.

    Attributes:
        status: The HTTP status of the answer.
        code: The error code of the daemon, when it gives one.
        detail: The message of the daemon.
    """

    status: int = 0
    code: str | None = None
    detail: str = ""


class NotFoundError(ApiError):
    """The sandbox, image, rule or execution does not exist (HTTP 404)."""


class ConflictError(ApiError):
    """The request conflicts with the current state, e.g. a name already in use (HTTP 409)."""


class InvalidInputError(ApiError):
    """The daemon rejected the request as invalid (HTTP 400)."""


class OperationFailedError(SandboxError):
    """The daemon reported the failure of an operation in a successful answer.

    E.g. in the progress stream of a creation.
    """


class ProtocolError(SandboxError):
    """An answer of the daemon could not be decoded."""


class UnsupportedVersionError(SandboxError):
    """The daemon reports an API version this release was not audited on.

    Attributes:
        found: The version the daemon reports.
        supported: The range this release supports.
    """

    found: str = ""
    supported: str = ""


class InvalidRequestError(SandboxError, ValueError):
    """A request was rejected before being sent."""


class InvalidHostPatternError(SandboxError, ValueError):
    """A text given to `HostPattern(...)` names no host a network rule can name.

    Raised by `HostPattern` and `HostPattern.parse()` alone. The same text in a rule elsewhere
    raises another class: `InvalidRequestError` from the client (`client.policy.apply()`,
    `Sandbox.allow_hosts()`, …), `InvalidSpecError` from a sandbox spec or a task.

    Attributes:
        pattern: The text that was given.
        reason: Why it names no host, e.g. `a host, not a URL: leave the scheme out`.
    """

    pattern: str | None = None
    reason: str | None = None


class HostFileError(SandboxError, OSError):
    """A file or directory of the host could not be accessed.

    Attributes:
        path: The path on the host.
    """

    path: str | None = None


class ArchiveError(SandboxError):
    """A tar archive could not be built or extracted."""


class CommandFailedError(SandboxError):
    """A command ran to completion with a non-zero exit code.

    Attributes:
        exit_code: The exit code of the command.
        stdout: Its standard output.
        stderr: Its standard error.
    """

    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""


class KitPackageError(SandboxError):
    """A kit package directory is missing or invalid.

    Attributes:
        path: The directory of the package.
    """

    path: str | None = None


class KitCompileError(SandboxError):
    """A kit could not be compiled with the `sbx` CLI."""


class InvalidKitError(SandboxError):
    """A kit the forge refuses, before anything is sent to the daemon.

    A kit not named as `sbx create` names one (a name without a slash that is not an agent, a
    mixin that names no directory), a mixin only the CLI resolves (an image, a ZIP file, a Git
    repository), a descriptor the forge cannot take (a `spec.yaml` that is not in the JSON
    subset of YAML, a capability a mixin may not declare), or a kit argument the kit does not
    declare or whose value it refuses.

    Attributes:
        kit: The kit refused, e.g. `docker.io/sbx/claude:latest` or a mixin.
        reason: Why it is refused.
    """

    kit: str | None = None
    reason: str | None = None


class KitForgeError(SandboxError):
    """A kit could not be forged without the `sbx` CLI.

    The kit policy of the daemon forbids it (signed kits required, local kits forbidden, a
    source not allowed), or the base kit is one only the CLI builds: a directory, a ZIP file
    or a Git repository. Give the kit cache the CLI (`KitCache(sbx="sbx")`) to compile such a
    kit.
    """


class InvalidSpecError(SandboxError, ValueError):
    """A sandbox spec breaks a rule of a launch, which the message names with its field.

    Raised by `SandboxSpec.from_json()` and `with_key()` for a form that is not one of a spec or
    of a key, and by `check()`, `check_keys()`, `launch()` and `launch_package()` before
    anything is created: no base kit or two, a host that is not a host pattern, a refusal that
    covers the host of a key or of an MCP server, a variable set twice, a relative path, mounts
    without a workspace, a key without a value, or a value no key reads. A task whose spec
    breaks a rule fails its run with it.
    """


class LaunchError(SandboxError):
    """A launch failed once its sandbox existed.

    The sandbox was removed, unless `kept` says it stays: kept by the spec
    (`keep_on_failure()`) or because it could not be removed. Its `id` then removes it, and no
    other sandbox of its name. The error of the daemon is its `__cause__`.

    Attributes:
        sandbox: The name of the sandbox.
        id: The identifier the daemon gave the sandbox at its creation.
        step: The step that failed, in the order of a launch: `network` (its HTTP rules),
            `keys` (pushing its keys) or `start` (its startup commands included).
        kept: Whether the sandbox stays.
    """

    sandbox: str | None = None
    id: str | None = None
    step: str | None = None
    kept: bool = False


class TaskError(SandboxError):
    """A task of a FastSandbox application failed or is misdeclared."""
