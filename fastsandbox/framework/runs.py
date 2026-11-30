"""The sandbox of a run: its spec, from the task and its inputs, and what is uploaded into it.

Each run of a task gets a sandbox of its own, launched from a `SandboxSpec` that the task and the
markers of its inputs describe, by `docker-sandbox-blueprint`: the kit of the task, its network
rules, its variables and resources, the host directories its inputs mount, and, for an agent
task, the keys its agent takes, read from the environment. What a spec does not hold, the
directories the inputs upload, is copied once the sandbox runs.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import _native
from ..blueprint import Keys, SandboxSpec
from ..exceptions import TaskError
from ..kits import Kit, KitPackage, Mixin
from ..models import Workspace
from .params import Mounted, Uploaded, WorkspaceDir

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..client import Client, Sandbox
    from .tasks import Task

__all__ = ["RunSandbox", "kit_spec", "report_network", "report_withheld", "run_sandbox", "upload"]


@dataclass(frozen=True)
class RunSandbox:
    """The sandbox of a run, before it is launched.

    Attributes:
        spec: What the sandbox receives.
        keys: The values of its keys, read from the environment.
        uploads: The host directories copied into it once it runs, as `(host path, target)`.
        package: The package the sandbox is launched on, when the spec names no base kit.
    """

    spec: SandboxSpec
    keys: Keys
    uploads: tuple[tuple[str, str], ...]
    package: KitPackage | None = None


async def run_sandbox(client: Client, task: Task, values: dict[str, Any]) -> RunSandbox:
    """The sandbox of a run of `task` on the inputs `values`.

    Raises:
        TaskError: When the inputs name two workspaces.
        InvalidKitError: When the kit is not named as the CLI names one.
        KitForgeError: When the kit is one only the CLI builds, for a cache that forges.
    """
    spec, package = await kit_spec(client, task.kit)
    uploads: list[tuple[str, str]] = []
    workspace = False
    for parameter in task.parameters:
        marker = parameter.marker
        value = values.get(parameter.name)
        if parameter.kind != "input" or marker is None or value is None:
            continue
        path = await asyncio.to_thread(_real_path, value)
        if isinstance(marker, WorkspaceDir):
            if workspace:
                raise TaskError(f"task {task.name} has more than one WorkspaceDir")
            workspace = True
            spec = spec.with_cloned_workspace(path) if marker.clone else spec.with_workspace(path)
        elif isinstance(marker, Mounted):
            mount = Workspace(dir=path, read_only=marker.read_only, target=marker.target)
            spec = spec.with_mount(mount)
        elif isinstance(marker, Uploaded):
            uploads.append((path, marker.target))
    spec = task.network.apply_to(spec)
    for key, value in task.env.items():
        spec = spec.with_env(key, value)
    if task.cpus is not None:
        spec = spec.with_cpus(task.cpus)
    if task.memory is not None:
        spec = spec.with_memory(task.memory)
    if task.keep:
        spec = spec.keep_on_failure()
    for server in task.mcp:
        spec = spec.with_mcp(server)
    if task.agent is not None:
        # Every key the agent takes, whatever the kit of the task: the kit of the agent, an
        # image, or a package of the agent, whose agent the spec cannot know before it is forged.
        spec = spec.with_keys_of(task.agent)
        # The variables the agent reads a key from in clear go as they are.
        for name in task.agent.forwarded_env:
            if (value := os.environ.get(name)) and name not in task.env:
                spec = spec.with_env(name, value)
    return RunSandbox(spec, Keys.from_env(spec), tuple(uploads), package)


async def kit_spec(
    client: Client, kit: Kit | KitPackage | str
) -> tuple[SandboxSpec, KitPackage | None]:
    """The spec of a sandbox of `kit`, its kit as the crate takes it, and its package if any.

    A package, held in memory or in a directory, is the base kit of a spec that names none
    (`SandboxSpec()`): the sandbox is launched on it (`SandboxSpec.launch_package`). A
    composition the forge takes, an agent or an image and its mixins, is written in the spec,
    and forged at launch through the kit cache of the client. Otherwise, a base kit only the CLI
    builds, or a cache that compiles, the cache makes the package the sandbox is launched on.

    Raises:
        InvalidKitError: When a kit is not named as the CLI names one, or a mixin is refused.
        KitForgeError: When the base kit is one only the CLI builds, for a cache that forges.
    """
    if isinstance(kit, KitPackage):
        return SandboxSpec(), kit
    kit = Kit.of(kit)
    kind, base = _native.kit_base(kit.base)
    if kind == "cli" or client.kits.compiles:
        return SandboxSpec(), await client.kits.package(client, kit)
    spec = SandboxSpec.agent(base) if kind == "agent" else SandboxSpec.base(base)
    for name, value in kit.args.items():
        spec = spec.with_arg(name, value)
    for mixin in kit.mixins:
        spec = spec.with_mixin(mixin if isinstance(mixin, Mixin) else Mixin.from_ref(mixin))
    return spec, None


async def upload(sandbox: Sandbox, uploads: Iterable[tuple[str, str]]) -> None:
    """Copies the contents of each host directory of `uploads` to its target in `sandbox`.

    The target may lie where only root can create it (`/work`): it is made as root, owned by
    the default user of the kit.
    """
    uploads = list(uploads)
    if not uploads:
        return
    owner = (await sandbox.exec("echo $(id -u):$(id -g)", check=True)).stdout.strip()
    for host_path, target in uploads:
        await sandbox.exec(
            ["sh", "-c", 'mkdir -p "$1" && chown "$2" "$1"', "sh", target, owner],
            user="0",
            check=True,
        )
        archive = await asyncio.to_thread(_contents_archive, host_path)
        await sandbox.upload_archive(target, archive)


def report_withheld(task: Task, sandbox: Sandbox, withheld: Iterable[str]) -> None:
    """Logs the credentials the daemon withholds from the sandbox of a run of `task`.

    The warning goes to the logger of the task, `fastsandbox.task.<name>`: the proxy injects
    nothing for them, the subscription of the agent included, and an agent without its
    credential fails later, for no reason it can give. A key given to the run from the
    environment goes through the proxy all the same.
    """
    services = sorted(withheld)
    if not services:
        return
    logging.getLogger(f"fastsandbox.task.{task.name}").warning(
        "%s [%s] the daemon withholds the credentials %s, which the kits of the sandbox "
        "declare: the proxy injects nothing for them, unless a key of the environment is "
        "given in their place",
        task.name,
        sandbox.name,
        ", ".join(services),
    )


def report_network(task: Task, sandbox: Sandbox, warning: str | None) -> None:
    """Logs that the allowances of a run of `task` restrict nothing, when the launch says so.

    The warning goes to the logger of the task, `fastsandbox.task.<name>`: the global policy of
    the daemon allows every host, as it does under the Open preset of `sbx`, so a task that
    allows hosts looks confined while it is not; only its refusals keep the sandbox from a host.
    """
    if warning:
        logging.getLogger(f"fastsandbox.task.{task.name}").warning(
            "%s [%s] %s", task.name, sandbox.name, warning
        )


def _real_path(value: Any) -> str:
    """The real absolute path of the host path `value`, as a mount needs it."""
    return str(Path(value).expanduser().resolve())


def _contents_archive(directory: str) -> bytes:
    """A tar archive of the contents of `directory`, at the root of the archive."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for entry in sorted(Path(directory).iterdir()):
            archive.add(entry, arcname=entry.name)
    return buffer.getvalue()
