"""The kits of the library end to end: named, checked, forged once, kept, saved and reused.

A sandbox is created from a kit package: what the `sbx` CLI would send the daemon for a kit,
which the library forges without the CLI, the base kit rebuilt from its published image. Forging
costs an image pull and an export, a few seconds; the `KitCache` is what makes it a cost paid
once per composition. What the example does:

1. It connects to the daemon.
2. Through a relay of its own, which counts the image pulls the forge asks the daemon for, it
   names kits as `sbx create` names them and checks them with `KitForge.check` before anything
   is pulled: an agent, an image, and what a name without a slash means. Then it forges a
   composition, the `shell` kit and a mixin written in Python, into a `KitCache` held in memory,
   and asks again: the second package comes from the cache, without a pull. A mixin changed is
   another composition, and a refresh makes one again: each is forged. Last, a cache keeps its
   packages in a directory, where a later cache, as a later process would, finds them.
3. It saves a package held in memory into a directory, and opens it again.
4. It saves the mixin into a directory, and reads it back as `sbx create --kit` reads one.
5. It writes MCP servers of the three kinds, their JSON forms, and the mixins that register them
   in Claude Code, Copilot and OpenCode.
6. It creates a sandbox from the package of the directory cache, and checks that the mixin ran;
   then it launches a sandbox spec on the package held in memory, nothing written for it, and
   checks the same.
7. With `--compile` only, it compiles the composition with the `sbx` CLI, ahead of time with
   `fastsandbox kits compile`, then takes the package from a `KitCache(sbx="sbx")`, and forges
   a mixin written in Python over every kit of that compiled package.

It needs Docker Sandboxes running for the current user, and the `sbx` CLI for `--compile`
alone, which takes a few minutes. The sandbox is deleted at the end; the caches, the saved
package and the saved mixin stay under `examples/target/kit-cache/`, emptied at every run, and
the images of the `shell` kit and of the mixin stay on the daemon, as the kit images of the
other examples do.

Run it with:

    just example kit-cache

or, to compile with the `sbx` CLI too:

    just example kit-cache --compile
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox import (
    Kit,
    KitCache,
    KitDescriptor,
    KitForge,
    KitPackage,
    LifecycleStep,
    McpServer,
    Mixin,
    SandboxSpec,
)
from fastsandbox.exceptions import InvalidKitError, KitForgeError, KitPackageError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastsandbox import Client

EXAMPLES = Path(__file__).resolve().parent
"""The directory of the examples."""

TARGET = EXAMPLES / "target" / "kit-cache"
"""What the example writes: the cache directories, a saved package and a saved mixin."""

MARKER = "/home/agent/kit-cache.txt"
"""The file the install command of the mixin writes in the sandbox."""

MARKER_TEXT = "installed by the cache-tools mixin"
"""What the install command writes into `MARKER`."""

TOOLS_PORT = 47813
"""The loopback port of the MCP server of the host the example describes; nothing serves it."""

DOCS_URL = "https://mcp.example.com/mcp"
"""The URL of the remote MCP server the example describes, in a reserved domain."""

COMPILE = "--compile"
"""The option of the command line that compiles the kit with the `sbx` CLI too."""

PULL = "POST /docker/images/create"
"""The request the forge sends the daemon to pull the image of a base kit."""

EXPORT = "GET /docker/images/export"
"""The request the forge sends the daemon to export that image and read its descriptor."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)
    # The example starts from an empty directory, as a first process does: a package kept there
    # by an earlier run would be taken without forging, and the counts below would differ.
    shutil.rmtree(TARGET, ignore_errors=True)
    TARGET.mkdir(parents=True)

    # 2. Put a relay between a second client and the daemon.
    # Every request of the client opens a connection of its own, so the relay sees each one,
    # and the example counts the image pulls the forge asks for. `counted` is an ordinary
    # client, connected to the socket of the relay instead of the one of the daemon.
    async with counting_relay(client.socket_path) as (socket, requests):
        counted = await fastsandbox.connect(socket)
        await names(counted, requests)
        # The composition of the example: the `shell` kit and a mixin written in Python.
        tools = tools_mixin()
        kit = Kit(base="shell", mixins=(tools,))
        # A cache given no directory keeps its packages in the memory of the process: nothing
        # is written on the host, and the next process forges them again. The cache of a
        # client, `client.kits`, is one of these, shared by the clients of the process.
        # (`FASTSANDBOX_KIT_CACHE`, when it is set, gives such a cache a directory.)
        memory = KitCache()
        print(f"the cache: {memory!r}")
        package = await in_memory(counted, requests, memory, kit)
        await changed(counted, requests, memory, tools)
        await refreshed(counted, requests, memory, kit)
        cached = await in_directory(counted, requests, kit)

    # 3. Save a package held in memory, and open it again.
    saved_and_opened(client, package)

    # 4. Save the mixin into a directory, and read it back as `sbx create --kit` does.
    mixin_dir = saved_mixin(tools)

    # 5. Describe MCP servers for the agent, and the mixins that register them.
    mcp_mixins()

    # 6. Create a sandbox from the package of the directory cache, to see it work, then launch
    # one on the package held in memory.
    await sandbox_from(client, cached)
    await launched_on(client, package)

    # 7. Compile the composition with the `sbx` CLI, when the command line asks for it.
    if COMPILE in sys.argv[1:]:
        await compiled(client, mixin_dir)
    else:
        print(f"not compiling with the sbx CLI: give {COMPILE} for that", file=sys.stderr)


async def names(client: Client, requests: list[str]) -> None:
    """Step 2a: kits named as `sbx create` names them, checked before anything is pulled."""
    # `KitForge.check` checks a composition the way the forge will: how each kit is named, the
    # arguments that name the base kit, and the kit policy of the daemon (signed kits, local
    # kits, allowed sources), which it reads. Nothing is pulled or written: a program finds out
    # that a kit cannot be forged before it pays for an image.
    forge = KitForge(client)
    start = len(requests)
    accepted = [
        # A name without a slash, as the base kit, is an agent `sbx` knows: `shell` is the plain
        # shell, the base of the others, `claude` the kit of Claude Code.
        Kit(base="shell"),
        # A name with a slash is a published image, which the forge rebuilds.
        Kit(base="docker.io/sbx/shell:latest"),
    ]
    for kit in accepted:
        await forge.check(kit)
        print(f"checked: {kit.label}")
    refused: list[tuple[str, Kit]] = [
        # Any other name without a slash is refused, as the CLI refuses it, whatever the
        # working directory holds: a base kit in a directory is written as a path.
        ("a base kit named without a slash that is no agent", Kit(base="tools")),
        # A mixin named without a slash is a directory of the working directory: there is none.
        ("a mixin named without a slash, and no such directory", Kit(mixins=("tools",))),
        # A mixin image is resolved by the CLI alone: the forge reads mixins from directories.
        ("a mixin image", Kit(mixins=("ghcr.io/acme/tools:1",))),
        # A base kit written as a path is a directory, which only the CLI builds.
        ("a base kit in a directory", Kit(base="./kits/my-kit")),
    ]
    for what, kit in refused:
        try:
            await forge.check(kit)
        except InvalidKitError as error:
            # The kit refused, and why: the same rules the audit measured on the CLI.
            print(f"refused, {what}: {error.kit}: {error.reason}")
        except KitForgeError as error:
            # A kit only the CLI builds: a cache given the `sbx` CLI compiles it (step 7).
            print(f"refused, {what}: {error}")
        else:
            raise SystemExit(f"error: {kit.label} was accepted")
    if pulls(requests[start:]):
        raise SystemExit("error: checking the kits pulled an image")
    print("the checks pulled nothing")


def tools_mixin() -> Mixin:
    """The mixin of the example, written in Python: one install command that writes `MARKER`."""
    install = (
        LifecycleStep(command=f"echo '{MARKER_TEXT}' > {MARKER}")
        .as_user("agent")
        .with_description("Writes the marker of the cache-tools mixin")
    )
    descriptor = KitDescriptor.mixin("Cache tools").with_version("1.0.0").with_install(install)
    # The reference names the mixin in the kit list of the sandbox; the daemon finds the mixin
    # by its image, so the path need not exist on the host.
    return Mixin(reference="/kits/cache-tools", descriptor=descriptor)


async def in_memory(client: Client, requests: list[str], cache: KitCache, kit: Kit) -> KitPackage:
    """Step 2b: a composition forged into a cache held in memory, then taken from it."""
    # The first package of a composition is forged: the daemon pulls the image of the base
    # kit, `docker.io/sbx/shell`, and exports it, so that the forge reads its descriptor.
    start, began = len(requests), time.perf_counter()
    package = await cache.package(client, kit)
    report(f"forged {kit.label}", requests[start:], began)
    if pulls(requests[start:]) != 1:
        raise SystemExit("error: the first package of the composition was not forged")

    # What the package records: its kits, the base kit pinned by digest; no directory, as it is
    # held in memory; no `sbx` version, as no CLI compiled it; the daemon API it was forged for.
    print(f"  kits: {', '.join(package.kit_refs)}")
    print(f"  dir: {package.dir}, compiled with sbx: {package.compiled_with}")
    print(f"  forged for the API {package.compiled_api}")
    # `suits(client)` is the test the cache runs before reusing a package: forged by this
    # version of the library for the API the daemon speaks.
    if not package.suits(client):
        raise SystemExit("error: the package forged now does not suit the daemon")
    print("  it suits the daemon")

    # The second time, the package comes from the cache: no pull, no export, no forge.
    start, began = len(requests), time.perf_counter()
    again = await cache.package(client, kit)
    report(f"asked again for {kit.label}", requests[start:], began)
    if requests[start:]:
        raise SystemExit(f"error: the cache sent the daemon {requests[start:]}")
    if again.kit_refs != package.kit_refs:
        raise SystemExit("error: the cache gave another package")
    print("  the same package, from the cache: the daemon heard nothing")
    return package


async def changed(client: Client, requests: list[str], cache: KitCache, tools: Mixin) -> None:
    """Step 2c: a mixin changed makes another composition, which the cache forges again."""
    # A composition is its base kit, its arguments and its mixins, the descriptor of a mixin
    # written in Python included (the text of the `spec.yaml` of a mixin directory, for one
    # read from the host). The same mixin at another version is another composition, although
    # its label, which names the mixin only, reads the same.
    newer = Mixin(reference=tools.reference, descriptor=tools.descriptor.with_version("1.0.1"))
    other = Kit(base="shell", mixins=(newer,))
    print(f"the mixin at version 1.0.1: the label still reads {other.label}")
    start, began = len(requests), time.perf_counter()
    await cache.package(client, other)
    report("asked for it", requests[start:], began)
    if pulls(requests[start:]) != 1:
        raise SystemExit("error: the changed mixin was taken for the same composition")


async def refreshed(client: Client, requests: list[str], cache: KitCache, kit: Kit) -> None:
    """Step 2d: a composition made again in place of the one the cache keeps."""
    # The cache never asks the registry whether a published kit moved: a refresh forges the
    # composition again, for a base kit whose image moved since, and keeps the new package in
    # place of the old one. A composition is made once at a time, whatever the callers and
    # their event loops: two refreshes at once forge it one after the other.
    start, began = len(requests), time.perf_counter()
    await cache.refresh(client, kit)
    report(f"refreshed {kit.label}", requests[start:], began)
    if pulls(requests[start:]) != 1:
        raise SystemExit("error: the refresh did not forge the composition again")


async def in_directory(client: Client, requests: list[str], kit: Kit) -> KitPackage:
    """Step 2e: packages kept in a directory, which a later cache finds there."""
    # Given a directory, a cache keeps each package in a directory of its own, named by its
    # composition, as well as in memory: the next process takes it from there, while it suits
    # the daemon. `FASTSANDBOX_KIT_CACHE` gives the cache of the process a directory the same
    # way, without a change to the program.
    directory = TARGET / "packages"
    start, began = len(requests), time.perf_counter()
    package = await KitCache(directory).package(client, kit)
    report(f"forged {kit.label} into {directory.relative_to(EXAMPLES)}", requests[start:], began)
    if package.dir is None or package.dir.parent != directory:
        raise SystemExit(f"error: the package was kept in {package.dir}")
    print(f"  kept in {package.dir.relative_to(EXAMPLES)}, its images files in it:")
    for image in package.images:
        where = Path(image.path).relative_to(package.dir) if image.path else "in memory"
        print(f"    {image.reference}: {where}")

    # A new cache of the same directory, as a later process makes it: it has nothing in memory,
    # finds the package in the directory, sees that it suits the daemon, and takes it.
    start, began = len(requests), time.perf_counter()
    later = await KitCache(directory).package(client, kit)
    report("a later cache of the same directory asked for it", requests[start:], began)
    if pulls(requests[start:]) or later.dir != package.dir:
        raise SystemExit("error: the later cache did not take the package of the directory")
    return later


def saved_and_opened(client: Client, package: KitPackage) -> None:
    """Step 3: a package held in memory, saved into a directory and opened from it."""
    # `save()` writes a package, its images included, into a directory of one's choice, which
    # replaces what was there: for a later process, a deployment, or `SandboxSpec.package(dir)`.
    # It returns the package of that directory.
    directory = TARGET / "saved"
    saved = package.save(directory)
    print(f"saved the package held in memory into {directory.relative_to(EXAMPLES)}")
    # `KitPackage.open()` reads it back, without the daemon: a package is plain files.
    opened = KitPackage.open(directory)
    if opened.kit_refs != package.kit_refs or saved.dir != opened.dir:
        raise SystemExit("error: the package opened is not the one saved")
    print(f"  opened again: {len(opened.kit_refs)} kits, suits the daemon: {opened.suits(client)}")
    # A directory that holds no package is a `KitPackageError`, which names the file missing.
    empty = TARGET / "empty"
    empty.mkdir()
    try:
        KitPackage.open(empty)
    except KitPackageError as error:
        print(f"  not a package, an empty directory: {error}")
    else:
        raise SystemExit("error: an empty directory opened as a package")


def saved_mixin(tools: Mixin) -> Path:
    """Step 4: the mixin written into a directory, and read back from it; returns the directory."""
    # `Mixin.save()` writes the mixin as the CLI reads a local kit: a directory whose
    # `spec.yaml` holds the descriptor in JSON behind its `# syntax=` line. The mixin it
    # returns is named after the directory and listed under its canonical path, as the CLI
    # lists a local kit.
    directory = TARGET / "mixins" / "cache-tools"
    saved = tools.save(directory)
    if saved.name != directory.name or Path(saved.reference) != directory.resolve():
        raise SystemExit(f"error: the saved mixin is listed as {saved.reference}")
    print(f"saved the mixin into {directory.relative_to(EXAMPLES)}, named {saved.name}:")
    print((directory / "spec.yaml").read_text(), end="")

    # `Mixin.from_ref()` reads a mixin as `sbx create --kit` takes it: a path written as one
    # (`./tools`, `/…`, `~/…`) names a directory, read from its `spec.yaml`.
    read = Mixin.from_ref(str(directory))
    if read.descriptor != tools.descriptor:
        raise SystemExit("error: the mixin read back declares something else")
    print(f"read back from its directory: the same descriptor as {tools.reference}")
    # A name without a slash names a directory of the working directory, and an image is one
    # only the CLI resolves: both are refused where the mixin is written.
    for text in ("cache-tools", "ghcr.io/acme/tools:1"):
        try:
            Mixin.from_ref(text)
        except InvalidKitError as error:
            print(f"refused, {text}: {error.reason}")
        else:
            raise SystemExit(f"error: {text} was read as a mixin")
    return directory


def mcp_mixins() -> None:
    """Step 5: MCP servers of the three kinds, their JSON forms, and the mixins registering them."""
    # A server of the host listens on a port of its loopback; the sandbox reaches it at
    # `host.docker.internal`, with a bearer token the creation request gives in `token_env`.
    host = McpServer.host("project-tools", TOOLS_PORT)
    # A remote server is called by the agent itself; behind a token, it is sent the content of
    # a variable of the sandbox, which a proxied key can make a placeholder.
    remote = McpServer.remote("docs", DOCS_URL).with_bearer_env("DOCS_MCP_TOKEN")
    # A stdio server is a program the agent starts inside the sandbox, as the user `agent`: it
    # reaches no host by itself and takes no token. Installing it is the work of another mixin.
    stdio = McpServer.stdio("files", "mcp-files").with_args("--root", "/home/agent")
    for server in (host, remote, stdio):
        # The JSON form is the one of `docker-sandbox-kit`, which a sandbox spec holds and a
        # program in another language writes; `from_json()` reads it back.
        form = server.to_json()
        if McpServer.from_json(form) != server:
            raise SystemExit(f"error: the JSON form of {server.name} reads back otherwise")
        print(f"{server.kind} server {server.name}: {json.dumps(form)}")
        print(f"  reached at {server.url or 'its standard input and output'}")

    # `Mixin.mcp()` is the mixin the crate builds: an install command per server, run as the
    # user `agent` when the sandbox is created, that registers it in the configuration of the
    # agent (`claude mcp add` for Claude Code, the configuration file of Copilot or OpenCode),
    # and the hosts of the servers reached at a URL allowed. The tokens are not part of it, so
    # that one package serves sandboxes with tokens of their own, given at their creation
    # (`host.env(token)`). Its JSON form is that of a `spec.yaml`, plain dictionaries.
    for agent in ("claude", "copilot", "opencode"):
        mixin = Mixin.mcp(agent, host, remote, stdio)
        form = mixin.descriptor.to_json()
        print(f"{mixin.reference}, composed in a Kit as any mixin is:")
        for capability in form["capabilities"]:
            config = capability.get("config", {})
            for step in config.get("install", []):
                print(f"  install: {step['description']}, as {step['user']}")
            for allowed in config.get("runtime", {}).get("allow", []):
                print(f"  allows {allowed}")
    # The command that registers the server of the host in Claude Code, its token read from the
    # variable of the sandbox when Claude Code connects.
    claude = Mixin.mcp("claude", host).descriptor.to_json()
    command = claude["capabilities"][0]["config"]["install"][0]["command"]
    print(f"Claude Code registers project-tools with: {command.splitlines()[-1]}")
    # An agent without an MCP adapter is refused where the mixin is written.
    try:
        Mixin.mcp("codex", host)
    except InvalidKitError as error:
        print(f"refused, codex: {error.reason}")
    else:
        raise SystemExit("error: an MCP mixin was built for codex")


async def sandbox_from(client: Client, package: KitPackage) -> None:
    """Step 6: a sandbox created from the cached package, its mixin checked."""
    # `client.create()` takes the package as it is: it loads the images of the package into the
    # daemon, then sends its creation request. The install command of the mixin runs at the
    # creation; the `async with` blocks delete the sandbox on the way out.
    name = fastsandbox.unique_name("example-kit-cache")
    creation = client.create(name, kit=package)
    async with creation as sandbox, sandbox.running():
        if creation.created and creation.created.withheld:
            print(f"the daemon withholds the credentials {', '.join(creation.created.withheld)}")
        marker = await sandbox.exec(["cat", MARKER], check=True)
        if marker.stdout.strip() != MARKER_TEXT:
            raise SystemExit(f"error: the sandbox holds {marker.stdout!r} in {MARKER}")
        print(f"sandbox {name}: the mixin ran, {MARKER} reads {marker.stdout.strip()!r}")
    print(f"sandbox {name} deleted")


async def launched_on(client: Client, package: KitPackage) -> None:
    """Step 6b: a sandbox spec launched on the package held in memory, its mixin checked."""
    # A sandbox spec names its kit as data: an agent, a published kit, or the directory of a
    # package. A package held in memory has none; `SandboxSpec()` names no base kit, and
    # `launch_package` launches it on the package given, as it is, with nothing written to a
    # directory. A spec that named a base kit of its own would be refused. The sandboxes of a
    # job launched this way share the one package, forged once.
    if package.dir is not None:
        raise SystemExit(f"error: the package of the memory cache lives in {package.dir}")
    spec = SandboxSpec()
    name = fastsandbox.unique_name("example-kit-cache")
    async with spec.launch_package(client, name, package=package) as lease:
        marker = await lease.sandbox.exec(["cat", MARKER], check=True)
        if marker.stdout.strip() != MARKER_TEXT:
            raise SystemExit(f"error: the sandbox holds {marker.stdout!r} in {MARKER}")
        print(f"sandbox {name}, launched on the package held in memory: {lease.report.kits}")
    print(f"sandbox {name} removed with its lease")


async def compiled(client: Client, mixin_dir: Path) -> None:
    """Step 7: the composition compiled with the `sbx` CLI, ahead of time, then taken from a cache.

    The CLI runs `sbx create` once, on a throw-away sandbox it removes, behind a proxy that
    captures what it sends: it builds what the forge cannot, a base kit in a directory or a Git
    repository, a mixin image, a `spec.yaml` written in YAML. It takes a few minutes for an
    agent kit; the kit images it pulls stay on the daemon.
    """
    # A cache given the `sbx` program compiles instead of forging. Given no directory, it keeps
    # its packages in `~/.cache/fastsandbox/kits` (or under `$XDG_CACHE_HOME`, or in
    # `$FASTSANDBOX_KIT_CACHE`), apart from those forged; the example gives it one of its own. A
    # package compiled suits the daemon of the `sbx` version that compiled it, and is compiled
    # again when the daemon runs another one, or when a mixin changed.
    directory = TARGET / "compiled"
    # The mixin is given as the CLI takes it, by its directory: the CLI never sees a mixin
    # written in Python (the compiler writes one into a directory for it).
    kit = Kit(base="shell", mixins=(str(mixin_dir),))

    # `fastsandbox kits compile` compiles a kit into the cache of the process, from a shell or
    # a deployment script, so that the programs that follow find it compiled:
    #
    #     fastsandbox kits compile claude --mixin ./kits/my-mixin --arg model=claude-haiku-5-5
    #
    # Its cache is the one `FASTSANDBOX_KIT_CACHE` names, here the directory of the example.
    command = ["kits", "compile", kit.base, "--mixin", str(mixin_dir)]
    print(f"compiling with the sbx CLI: fastsandbox {' '.join(command)}", file=sys.stderr)
    began = time.perf_counter()
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "fastsandbox",
        *command,
        env={**os.environ, "FASTSANDBOX_KIT_CACHE": str(directory)},
    )
    if await process.wait() != 0:
        raise SystemExit(f"error: fastsandbox kits compile exited with {process.returncode}")
    print(f"compiled by the command in {time.perf_counter() - began:.1f} s")

    # The program takes the package from a cache of the same directory: the composition is the
    # same, so the package compiled by the command suits, and nothing is compiled again.
    began = time.perf_counter()
    package = await KitCache(directory, sbx="sbx").package(client, kit)
    if package.dir is None or package.dir.parent != directory:
        raise SystemExit(f"error: the compiled package was taken from {package.dir}")
    print(
        f"taken from the cache in {time.perf_counter() - began:.2f} s: compiled with sbx "
        f"{package.compiled_with}, kits {', '.join(package.kit_refs)}"
    )
    # `KitCache(sbx="sbx")` takes the place of the forge everywhere a cache is given:
    # `FastSandbox(kits=KitCache(sbx="sbx"))` compiles the kits of an application, and
    # `spec.launch(client, cache=...)` the kit of a sandbox spec.

    # A package compiled once takes mixins forged without the CLI all the same: `forge_over`
    # keeps every kit of the package, its base kit and the mixin it was compiled with, their
    # images included, and composes the mixins given after them. It is what a spec of a
    # compiled package does with its own mixins, network rules and MCP servers, and what
    # makes a kit only the CLI resolves, a mixin given by image or Git, compiled once, take
    # mixins written in code.
    extra = Mixin(
        reference="/kits/compiled-extra",
        descriptor=KitDescriptor.mixin("Compiled extra").with_install(
            LifecycleStep(command="true").with_description("Composed over the compiled package")
        ),
    )
    over = await KitForge(client).forge_over(package, [extra])
    if over.kit_refs != [*package.kit_refs, extra.reference]:
        raise SystemExit(f"error: forged over the compiled package: {over.kit_refs}")
    print(f"forged over the compiled package, without the CLI: {', '.join(over.kit_refs)}")


def report(what: str, requests: list[str], began: float) -> None:
    """Prints what a call of the cache cost: its time, and the pulls and exports it asked for."""
    exports = sum(request.startswith(EXPORT) for request in requests)
    print(
        f"{what}: {time.perf_counter() - began:.2f} s, image pulls: {pulls(requests)}, "
        f"exports: {exports}"
    )


def pulls(requests: list[str]) -> int:
    """How many of `requests` pull an image."""
    return sum(request.startswith(PULL) for request in requests)


@contextlib.asynccontextmanager
async def counting_relay(daemon: Path) -> AsyncIterator[tuple[Path, list[str]]]:
    """A socket relaying each connection to the socket `daemon`, and the requests it carried.

    Not a use of the library: the example puts it between a client and the daemon to see what
    the forge asks for. The client opens a connection per request, so the first line of each
    connection is a request, recorded as its method and its path.
    """
    requests: list[str] = []

    async def relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        upstream_reader, upstream_writer = await asyncio.open_unix_connection(daemon)
        line = await reader.readline()
        method, _, target = line.decode("latin-1").partition(" ")
        requests.append(f"{method} {target.split(' ', 1)[0].split('?', 1)[0]}")
        upstream_writer.write(line)
        try:
            await asyncio.gather(pipe(reader, upstream_writer), pipe(upstream_reader, writer))
        finally:
            writer.close()
            upstream_writer.close()

    with tempfile.TemporaryDirectory(prefix="fastsandbox-relay-") as directory:
        socket = Path(directory) / "relay.sock"
        server = await asyncio.start_unix_server(relay, path=str(socket))
        async with server:
            yield socket, requests


async def pipe(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
    """Copies `source` into `sink` until `source` ends, then ends `sink`."""
    with contextlib.suppress(ConnectionError):
        while data := await source.read(1 << 16):
            sink.write(data)
            await sink.drain()
        if sink.can_write_eof():
            sink.write_eof()


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
