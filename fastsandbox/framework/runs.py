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
from ..blueprint import Keys, KeySpec, SandboxSpec
from ..exceptions import TaskError
from ..kits import Agent, Kit, KitPackage, Mixin
from ..models import Workspace
from .params import Mounted, Uploaded, WorkspaceDir

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..client import Client, Sandbox
    from .tasks import Task

__all__ = ["RunSandbox", "agent_keys", "kit_spec", "report_withheld", "run_sandbox", "upload"]


@dataclass(frozen=True)
class RunSandbox:
    """The sandbox of a run, before it is launched.

    Attributes:
        spec: What the sandbox receives.
        keys: The values of its keys, read from the environment.
        uploads: The host directories copied into it once it runs, as `(host path, target)`.
    """

    spec: SandboxSpec
    keys: Keys
    uploads: tuple[tuple[str, str], ...]


async def run_sandbox(client: Client, task: Task, values: dict[str, Any]) -> RunSandbox:
    """The sandbox of a run of `task` on the inputs `values`.

    Raises:
        TaskError: When the inputs name two workspaces, mount host paths without a workspace, or
            the kit is a package held in memory.
        InvalidKitError: When the kit is not named as the CLI names one.
        KitForgeError: When the kit is one only the CLI builds, for a cache that forges.
    """
    spec = await kit_spec(client, task.kit)
    uploads: list[tuple[str, str]] = []
    workspace = False
    mounted = False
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
            mounted = True
        elif isinstance(marker, Uploaded):
            uploads.append((path, marker.target))
    if mounted and not workspace:
        # The daemon mounts further directories only beside a workspace, and refuses the
        # creation otherwise: refused here, before anything is forged or created.
        raise TaskError(
            f"task {task.name} mounts host paths without a WorkspaceDir: the daemon mounts"
            " further directories only beside a workspace"
        )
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
        spec = agent_keys(spec, task.agent)
        # The variables the agent reads a key from in clear go as they are.
        for name in task.agent.forwarded_env:
            if (value := os.environ.get(name)) and name not in task.env:
                spec = spec.with_env(name, value)
    return RunSandbox(spec, Keys.from_env(spec), tuple(uploads))


def agent_keys(spec: SandboxSpec, agent: Agent) -> SandboxSpec:
    """`spec`, given every key `agent` takes, as its profile says (`Agent.keys`).

    One optional key of its service for each variable the agent reads it from, as
    `SandboxSpec.with_agent_keys` gives them to a spec of the agent; whatever the kit of the task
    is, an image or a package of the agent included, whose agent the spec cannot know before it
    is forged. A key the environment does not hold, or whose service no kit declares, is left
    out.
    """
    known = {key["env"] for key in spec.to_json().get("keys", [])}
    for key in agent.keys:
        for env in key.env:
            if env not in known:
                spec = spec.with_key(KeySpec.for_service(env, key.service).optional())
                known.add(env)
    return spec


async def kit_spec(client: Client, kit: Kit | KitPackage | str) -> SandboxSpec:
    """The spec of a sandbox of `kit`, its kit as the crate takes it.

    A package is launched from its directory. A composition the forge takes, an agent or an
    image and its mixins, is written in the spec, and forged at launch through the kit cache of
    the client. Otherwise, a base kit only the CLI builds, or a cache that compiles, the cache
    makes the package, into its directory.

    Raises:
        TaskError: When `kit` is a package held in memory, which a spec cannot name.
        InvalidKitError: When a kit is not named as the CLI names one, or a mixin is refused.
        KitForgeError: When the base kit is one only the CLI builds, for a cache that forges.
    """
    if isinstance(kit, KitPackage):
        if kit.dir is None:
            raise TaskError(
                "a kit package held in memory cannot be launched: save it into a directory "
                "first (package.save(dir)), or give the task its composition (Kit)"
            )
        return SandboxSpec.package(kit.dir)
    kit = Kit.of(kit)
    kind, base = _native.kit_base(kit.base)
    if kind == "cli" or client.kits.compiles:
        package = await client.kits.package(client, kit)
        # A cache that compiles keeps its packages in its directory.
        return SandboxSpec.package(package.dir or "")
    spec = SandboxSpec.agent(base) if kind == "agent" else SandboxSpec.base(base)
    for name, value in kit.args.items():
        spec = spec.with_arg(name, value)
    for mixin in kit.mixins:
        spec = spec.with_mixin(mixin if isinstance(mixin, Mixin) else Mixin.from_ref(mixin))
    return spec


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
