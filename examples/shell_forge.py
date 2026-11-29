"""A shell sandbox from a package forged without the `sbx` CLI, with mixins written in Python.

The daemon cannot resolve a kit by itself: a kit package holds what the `sbx`
CLI would send it, and every sandbox of the kit is created from it through the
socket alone. `KitForge` makes the package itself, without the CLI, not even
once:

- the **base kit** is `docker.io/sbx/shell:latest`, rebuilt from its
  published image: the daemon pulls and exports it, and the descriptor of the
  kit is read from the image;
- a **mixin written in Python** (`KitDescriptor`, `LifecycleStep`): an
  install command given the variables of the MCP gateway of the sandbox, a
  startup command run in the background, a host allowed and one denied while
  the sandbox runs; it is also written as a kit directory the CLI reads
  (`Mixin.save`);
- a **mixin read from its directory**,
  [`json-mixin`](kits/json-mixin/spec.yaml), a `spec.yaml` written in the
  JSON subset of YAML (`Mixin.read`, or `Mixin.from_ref` as `sbx create --kit`
  names it).

Before anything is forged, the example shows what the forge refuses: the
library refuses a mixin where it is written, with the kit and the reason
(`InvalidKitError`), rather than sending the daemon a kit it would half apply;
a kit only the CLI resolves is refused before anything is pulled
(`KitForge.check`). A mixin directory that does not exist is no refusal of the
kit, but a file of the host that cannot be read (`HostFileError`). Kits are
named as the CLI takes them (`KitRef`): `shell` is the agent, `./my-kit` a
directory only the CLI builds.

Once forged, the package is shown to be a creation request and its images:
the request assembled again from its parts (`CreateRequest.for_agent`), then
the package assembled by hand from its request and its images
(`KitPackage.in_memory`, `PackageImage.in_memory`), as a kit forger of one's
own would. Last, the package saved on the host gives its base kit to another
composition (`KitForge.forge_over_base`), without pulling the image again.

The package is forged in memory, its images too: nothing is written on the
host (`KitPackage.dir` is `None`), and it is tied to the API of the daemon it
was forged for (`compiled_api`, `KitPackage.suits`), not to an `sbx` version.
The sandbox created from it runs both mixins; the daemon applies the network
rules of the first as rules of the sandbox, and removes them with it.

It needs the daemon running for the current user, and no `sbx` CLI. It writes
under `examples/target/forged/`, replaced at every run: the Python mixin as a
kit directory (`forged-tools`), the package saved from memory
(`shell-forge-saved`, `KitPackage.save`), the same kit forged straight into
a directory (`shell-forge`), and the base kit of the saved package composed
again with the JSON mixin (`shell-forge-reused`); packages are opened again, as a later
process does (a `KitCache` given a directory keeps its packages that way). The
sandbox is deleted at the end; the images of the base kit and of the mixins
stay on the daemon, as the kit images of the other examples do.

Run it with:

    just example shell-forge
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

import fastsandbox
from fastsandbox import Kit, KitDescriptor, KitForge, KitPackage, KitRef, LifecycleStep, Mixin
from fastsandbox.exceptions import ApiError, HostFileError, InvalidKitError, KitForgeError
from fastsandbox.models import CreateRequest, PackageImage

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastsandbox import Client, Sandbox

EXAMPLES = Path(__file__).resolve().parent
"""The directory of the examples."""

FORGED = EXAMPLES / "target" / "forged"
"""Where the example writes what it keeps on the host."""

SAVED_MIXIN = FORGED / "forged-tools"
"""Where the mixin written in Python is saved as a kit directory the CLI reads."""

SAVED = FORGED / "shell-forge-saved"
"""Where the package forged in memory is saved."""

OUTPUT = FORGED / "shell-forge"
"""Where the same kit is forged straight into a directory."""

REUSED = FORGED / "shell-forge-reused"
"""Where the base kit of the saved package is composed again with the JSON mixin."""

BASE = "docker.io/sbx/shell:latest"
"""The published base kit, rebuilt from its image."""

JSON_MIXIN = EXAMPLES / "kits" / "json-mixin"
"""The mixin read from its directory."""

INSTALLED = "/home/agent/forged-tools.txt"
"""The file the install command of the Python mixin writes."""

STARTED = "/tmp/forged-tools-started.txt"
"""The file the startup command of the Python mixin writes."""

JSON_MARKER = "/home/agent/json-mixin.txt"
"""The file the install command of the JSON mixin writes."""

ALLOWED = "docs.example.com:443"
"""The host the Python mixin allows, in a reserved domain; the example never calls it."""

DENIED = "ads.example.com"
"""The host the Python mixin denies."""

STARTUP_WAIT = 10
"""How long the startup command, run in the background, may take, in seconds."""


async def main() -> None:
    """Runs the example."""
    # 1. Connect to the daemon of the current user.
    # `connect()` finds the socket the `sbx` CLI uses, checks the health and the API version
    # of the daemon, and raises `DaemonUnavailableError` when it is not running. One client
    # serves the whole program: it opens a connection per request.
    client = await fastsandbox.connect()
    print(f"sandboxd {client.health.version} (API {client.health.api_version})", file=sys.stderr)
    forge = KitForge(client)

    # 2. See what the forge refuses, before anything is pulled or sent.
    # A mixin the forge cannot take is refused where it is written, with the kit and the
    # reason, rather than sent to a daemon that would half apply it; a kit only the CLI
    # resolves is refused before anything is pulled.
    await refusals(forge)

    # 3. Write a mixin in Python, and save it as a kit directory the CLI reads.
    # A `KitDescriptor` holds what a mixin declares, the descriptor of its `spec.yaml`, built
    # in Python; a `Mixin` lists it under a reference, and is checked by the rules of the
    # forge as it is made. `to_spec()` is the text of its `spec.yaml`. `save()` writes it
    # into a directory, for `sbx create --kit` or a `KitCache` that compiles with the CLI,
    # and returns the mixin of that directory, listed under its canonical path.
    tools = tools_mixin()
    print("the mixin written in Python, as its spec.yaml:")
    print(tools.descriptor.to_spec())
    saved_mixin = tools.save(SAVED_MIXIN)
    if saved_mixin.descriptor != tools.descriptor:
        raise SystemExit("error: the saved mixin declares something else")
    print(
        f"the mixin written as a kit directory the CLI reads, "
        f"{Path(saved_mixin.reference).relative_to(EXAMPLES)}, named {saved_mixin.name}"
    )

    # 4. Read a mixin from its directory.
    # A descriptor can be read and inspected alone, without forging. `Mixin.read()` reads
    # the mixin of a directory, listed under its canonical path; `Mixin.from_ref()` reads a
    # mixin named as `sbx create --kit` names it, here by its path: the same mixin.
    descriptor = KitDescriptor.read(JSON_MIXIN / "spec.yaml")
    print(f"the descriptor of {descriptor.display_name}: version {descriptor.version}")
    read = Mixin.read(JSON_MIXIN)
    print(f"the mixin read from its directory: {read.name}, listed as {read.reference}")
    if Mixin.from_ref(str(JSON_MIXIN)) != read:
        raise SystemExit("error: the mixin named as sbx create takes it is another one")
    print("the same mixin, named as `sbx create --kit` takes it")

    # 5. Check the composition, then forge it in memory.
    # The other examples take the published kit of the `shell` agent as it is
    # (`client.package("shell")`); this one composes a package of its own. A `Kit` composes
    # a base kit with mixins, in order: here the published kit `BASE`, named by its image.
    # `check()` checks it without pulling anything: the base kit, the arguments that name it,
    # and the kit policy of the daemon. `forge()` then has the daemon pull and export the
    # image of the base kit, reads the descriptor of the kit from it, and rebuilds the kit;
    # each mixin becomes a source image of its own and an artifact of the request. Without
    # an output directory, the package and its images stay in memory.
    kit = Kit(base=BASE, mixins=(tools, read))
    await forge.check(kit)
    print(
        f"forging the package: {BASE} rebuilt from its image, then both mixins",
        file=sys.stderr,
    )
    package = await forge.forge(kit)
    describe(package, client)
    by_hand(package)

    # 6. Create a sandbox from the package, and check what both mixins did.
    # `client.create()` takes a package as it is: it loads the images of the package the
    # daemon does not hold yet, the source images of the mixins here, then creates the
    # sandbox. The daemon withholds from a sandbox the credentials its kits declare and no
    # bindings file authorizes; the shell kit and these mixins declare none. The rules of
    # the Python mixin are created with the sandbox, as rules named after it:
    # `kit:<sandbox>` for the allow, `kit:<sandbox>:deny` for the deny. The install commands
    # ran at the creation, the startup command runs at the start `sandbox.running()` makes.
    # The `async with` block deletes the sandbox on the way out, also when a check fails or
    # Ctrl-C is pressed, and the daemon its rules with it.
    name = fastsandbox.unique_name("example-forge")
    rule = f"kit:{name}"
    creation = client.create(name, kit=package)
    async with creation as sandbox, sandbox.running():
        if creation.created and creation.created.withheld:
            print(f"the daemon withholds: {', '.join(creation.created.withheld)}")
        await check_mixins(sandbox)
        if not await has_rule(client, rule, ALLOWED):
            raise SystemExit("error: the daemon did not apply the allow rule")
        if not await has_rule(client, f"{rule}:deny", DENIED):
            raise SystemExit("error: the daemon did not apply the deny rule")
        print(
            f"the daemon applied the network rules of the mixin: {rule} allows {ALLOWED}, "
            f"{rule}:deny denies {DENIED}"
        )
    if await has_rule(client, rule, ALLOWED):
        raise SystemExit("error: the rule outlived its sandbox")
    print("the daemon removed the rules with the sandbox")

    # 7. Keep the package on the host: saved from memory, and forged into a directory.
    await kept(client, forge, kit, package)


async def refusals(forge: KitForge) -> None:
    """Shows what the forge refuses, each with its kit and its reason.

    A mixin may not declare a credential, nor be written in YAML, nor hold a step without a
    command or a host written as a URL: the library refuses it where it is written, before
    any sandbox. A kit only the CLI resolves, a mixin named as an image or a base kit in a
    directory, is refused before anything is pulled.

    Raises:
        SystemExit: When something the forge refuses is accepted.
    """
    # A forged mixin declares what the audit of the crate measured the daemon accepting from
    # one: install and startup commands, and network rules. Anything else, a credential
    # here, is refused before it reaches the daemon.
    credential = {
        "schemaVersion": "3",
        "kind": "mixin",
        "displayName": "Credential",
        "capabilities": [
            {"type": "com.docker.sandbox/credential@1", "config": {"service": "example"}}
        ],
    }
    refused("a credential", lambda: KitDescriptor.from_json(credential))
    # The forge reads a `spec.yaml` written in the JSON subset of YAML, which the `sbx` CLI
    # reads too; a YAML one is the CLI's to compile.
    yaml = 'schemaVersion: "3"\nkind: mixin\ndisplayName: YAML\n'
    refused("a spec.yaml in YAML", lambda: KitDescriptor.parse(yaml))
    nothing = KitDescriptor.mixin("Nothing").with_install(LifecycleStep(command="  "))
    refused(
        "a step without a command", lambda: Mixin(reference="/kits/nothing", descriptor=nothing)
    )
    # The hosts of a mixin are checked as those of a network rule are.
    url = KitDescriptor.mixin("URL").with_network_allow("https://docs.example.com")
    refused("a host written as a URL", lambda: Mixin(reference="/kits/url", descriptor=url))
    # A name with a slash is an image, which only the CLI resolves as a mixin.
    refused("a mixin named as an image", lambda: Mixin.from_ref("ghcr.io/acme/tools:1"))

    # `KitRef.base` reads a text as `sbx create <kit>` reads its base kit, without forging: a
    # name without a slash is an agent, `shell` here; a name with a slash an image; a path
    # written as one a directory, which only the CLI builds.
    shell = KitRef.base("shell")
    if (shell.kind, shell.agent) != ("agent", fastsandbox.Agent.SHELL):
        raise SystemExit(f"error: sbx create shell takes {shell!r}")
    print(f"sbx create shell takes {shell!r}")
    directory = KitRef.base("./my-kit")
    if directory.kind != "local":
        raise SystemExit(f"error: sbx create ./my-kit takes {directory!r}")
    print(f"sbx create ./my-kit takes {directory!r}, a directory only the CLI builds")
    # A base kit written as a path is a directory, which only the CLI builds: `check()`
    # tells it without pulling anything, as a `KitForgeError`, and `forge()` refuses it all
    # the same.
    local = Kit.of(directory)
    try:
        await forge.check(local)
    except KitForgeError as error:
        print(f"refused, a base kit in a directory: {error}")
    else:
        raise SystemExit("error: a base kit in a directory was accepted")
    try:
        await forge.forge(local)
    except KitForgeError:
        print("the forge refuses to forge it too")
    else:
        raise SystemExit("error: a base kit in a directory was forged")

    # A directory that does not exist is no refusal of the kit: the error is the one of a
    # file of the host, an `OSError` too, kept as the crates report it, and classified as
    # the errors of the daemon are: not one of them, and not worth retrying.
    try:
        Mixin.read(JSON_MIXIN.with_name("json-mixin-missing"))
    except HostFileError as error:
        print(
            f"not read, a missing mixin directory: {error} (an error of the daemon: "
            f"{isinstance(error, ApiError)}, worth retrying: {error.transient})"
        )
    else:
        raise SystemExit("error: a missing mixin directory was read")


def refused(what: str, make: Callable[[], object]) -> None:
    """Checks that `make` raises `InvalidKitError`, and prints its kit and its reason.

    A refused kit names itself and the reason, and retrying never helps: the error is not
    transient.

    Raises:
        SystemExit: When `make` succeeds, or its refusal is reported as transient.
    """
    try:
        make()
    except InvalidKitError as error:
        if error.transient:
            raise SystemExit(f"error: {what}, refused, is reported as transient") from None
        print(f"refused, {what}: kit {error.kit}, {error.reason}")
    else:
        raise SystemExit(f"error: {what} was accepted")


def tools_mixin() -> Mixin:
    """The mixin written in Python: an install command, a startup command and network rules.

    An install command runs once, when the sandbox is created; a startup command at each of
    its starts, here in the background. Both run as `agent`, the user of the kit.
    """
    install = (
        LifecycleStep(
            command=(
                f"echo 'forged tools installed' > {INSTALLED}; "
                f'echo "gateway: ${{MCP_GATEWAY_URL:-none}}" >> {INSTALLED}'
            )
        )
        .as_user("agent")
        .with_description("Writes the marker of the forged tools")
        # Install commands run in an emptied environment: the step names the variables it
        # needs, here those that name the MCP gateway of the sandbox.
        .with_gateway_env()
    )
    startup = LifecycleStep(command=f"date > {STARTED}").as_user("agent").in_background()
    descriptor = (
        KitDescriptor.mixin("Forged tools")
        .with_description("Mixin of the fastsandbox examples, written in Python")
        .with_version("0.1.0")
        # Rules added while the sandbox runs; a deny wins over any allow.
        .with_network_allow(ALLOWED)
        .with_network_deny(DENIED)
        .with_install(install)
        .with_startup(startup)
    )
    # The reference is a path whose last part names the mixin; the daemon finds the mixin
    # by its image, so the path need not exist.
    return Mixin(reference="/kits/forged-tools", descriptor=descriptor)


def describe(package: KitPackage, client: Client) -> None:
    """Prints what the package forged in memory holds, and checks that nothing was written.

    Raises:
        SystemExit: When the package was written, compiled by the CLI, or forged for
            another API.
    """
    if package.dir is not None:
        raise SystemExit(f"error: the package was written to {package.dir}")
    if package.compiled_with is not None:
        raise SystemExit("error: the package was compiled by the sbx CLI")
    # A forged package suits the daemon of the API it was forged for, while this version
    # of the library forges as it does: a `KitCache` uses it again on that condition.
    if package.compiled_api != client.health.api_version or not package.suits(client):
        raise SystemExit(f"error: the package was forged for the API {package.compiled_api}")
    print(
        f"the package holds {len(package.kit_refs)} kits, compiled by no sbx, "
        f"for the daemon API {package.compiled_api}:"
    )
    for reference in package.kit_refs:
        print(f"  {reference}")
    for image in package.images:
        if image.path is not None:
            raise SystemExit(f"error: the image {image.reference} is a file")
        print(f"  image {image.reference or '(no reference)'}, in memory")
    # A package is a creation request and the images it needs, loaded into the daemon
    # before the request is sent: a request for the agent its base kit describes, with the
    # kits of the package and their artifacts, which the package replays for each sandbox.
    agent = package.agent
    if agent is None:
        raise SystemExit("error: the package names no agent")
    request = package.request("example")
    if request.name != "example":
        raise SystemExit(f"error: the request creates {request.name}")
    if request.agent != agent.name:
        raise SystemExit(f"error: the request is one for the {request.agent} agent")
    if request.kits != package.kit_refs:
        raise SystemExit("error: the request names other kits")
    if len(request.kit_artifacts) != len(request.kits):
        raise SystemExit("error: a kit of the request has no artifact")
    if request.kit_artifacts != package.kit_artifacts:
        raise SystemExit("error: the request holds other artifacts than the package")
    print(
        f"its creation request is one for the {request.agent} agent with these kits and their "
        f"{len(request.kit_artifacts)} artifacts"
    )


async def check_mixins(sandbox: Sandbox) -> None:
    """Checks that the commands of both mixins ran in `sandbox`.

    Raises:
        SystemExit: When a command of a mixin did not run.
    """
    installed = (await output(sandbox, f"cat {INSTALLED}")).splitlines()
    if installed[:1] != ["forged tools installed"]:
        raise SystemExit("error: the install command did not run")
    gateway = installed[1] if len(installed) > 1 else "gateway: unknown"
    print(f"the install command of the Python mixin ran, and saw the MCP {gateway}")

    # The startup command runs in the background: wait for its file.
    tries = STARTUP_WAIT * 2
    started = await output(
        sandbox,
        f"for i in $(seq {tries}); do [ -s {STARTED} ] && break; sleep 0.5; done; cat {STARTED}",
    )
    if not started.strip():
        raise SystemExit("error: the startup command did not run")
    print(f"its startup command ran in the background, at {started.strip()}")

    marker = await output(sandbox, f"cat {JSON_MARKER}")
    if marker != "json-mixin installed\n":
        raise SystemExit("error: the JSON mixin did not run")
    print(f"the install command of the JSON mixin ran: {marker.strip()}")


async def output(sandbox: Sandbox, script: str) -> str:
    """The standard output of `script`, run with `sh -c` in `sandbox`."""
    return (await sandbox.exec(["sh", "-c", script], check=True)).stdout


async def has_rule(client: Client, rule: str, host: str) -> bool:
    """Whether the daemon holds the network rule `rule` for `host`."""
    bare = host.split(":", 1)[0]
    rules = (await client.policy.rules()).rules
    return any(r.name == rule and any(bare in resource for resource in r.resources) for r in rules)


def by_hand(package: KitPackage) -> None:
    """Assembles the package again from its parts, as a kit forger of one's own would.

    Raises:
        SystemExit: When the request or the package assembled differs from the one forged.
    """
    # A package is a creation request and the images it needs. The request assembled from
    # its parts, as a forger assembles it, is the one the package replays: a request for the
    # agent of the base kit (`CreateRequest.for_agent`, no kit yet, images pulled when
    # missing), given the kits of the package and their artifacts. `{{name}}` stands for the
    # name of each sandbox.
    agent = package.agent
    if agent is None:
        raise SystemExit("error: the package names no agent")
    assembled = CreateRequest.for_agent("{{name}}", agent.name).model_copy(
        update={"kits": package.kit_refs, "kit_artifacts": package.kit_artifacts}
    )
    if assembled != package.request("{{name}}"):
        raise SystemExit("error: the request assembled from the package differs from its own")
    print(
        f"its creation request is a request for the {agent.name} agent with these kits and "
        "their artifacts (CreateRequest.for_agent)"
    )
    # The images of a package forged in memory hold their archives in memory: `images` lists
    # them, `image_archive(index)` gives the bytes of one. `PackageImage.in_memory` makes an
    # image of an archive, loaded under its reference when the daemon does not hold it yet,
    # and `KitPackage.in_memory` a package of a request and its images: all a package needs
    # to create sandboxes.
    images = []
    for index, image in enumerate(package.images):
        if image.reference is None or image.path is not None:
            raise SystemExit("error: an image of the package built in memory is not in memory")
        archive = package.image_archive(index)
        print(f"  image {image.reference}: {len(archive)} bytes, in memory")
        images.append(PackageImage.in_memory(image.reference, archive))
    rebuilt = KitPackage.in_memory(assembled, images)
    if rebuilt.request("{{name}}") != package.request("{{name}}") or len(rebuilt.images) != len(
        package.images
    ):
        raise SystemExit("error: the package assembled by hand differs from the one built")
    print(
        f"the same package assembled by hand from its request and its {len(rebuilt.images)} "
        "images (KitPackage.in_memory)"
    )


async def kept(client: Client, forge: KitForge, kit: Kit, package: KitPackage) -> None:
    """Saves `package` into `SAVED`, forges `kit` into `OUTPUT`, and opens both again.

    A package held in memory is gone with the process: `save()` writes it, images included,
    beside the directory, then renames it into place, replacing a package already there, so
    that a half-written package never sits there. `forge(kit, output=...)` forges
    straight into one. `KitPackage.open()` opens either without forging, as a later process
    does; it still suits the daemon while the API is the one it was forged for.

    Raises:
        SystemExit: When a package is written elsewhere, its images are not files of its
            directory, or the package opened differs from the one in memory or does not suit
            the daemon.
    """
    saved = package.save(SAVED)
    if saved.dir is None or saved.dir.resolve() != SAVED:
        raise SystemExit("error: the package was saved elsewhere")
    # Each image of a package kept in a directory is an archive of that directory: the package
    # moves, or serves a later process, with the directory alone.
    if elsewhere := images_outside(saved, SAVED):
        raise SystemExit(f"error: images not kept in {SAVED}: {', '.join(elsewhere)}")
    print(
        f"the package, forged in memory, saved to {SAVED.relative_to(EXAMPLES)}: "
        f"its {len(saved.images)} images are now files of that directory"
    )
    reopened = KitPackage.open(SAVED)
    if reopened.kit_refs != package.kit_refs or not reopened.suits(client):
        raise SystemExit("error: the saved package opened again differs")
    # The package kept holds what the one in memory holds: the same kits, the same images.
    if references(reopened) != references(package):
        raise SystemExit("error: the package kept holds other images than in memory")
    print("opened again from it: the same kits, and it suits the daemon")

    forged = await forge.forge(kit, output=OUTPUT)
    if forged.dir is None or forged.dir.resolve() != OUTPUT:
        raise SystemExit("error: the package was forged elsewhere")
    if elsewhere := images_outside(forged, OUTPUT):
        raise SystemExit(f"error: images not kept in {OUTPUT}: {', '.join(elsewhere)}")
    print(
        f"the same kit forged into {OUTPUT.relative_to(EXAMPLES)}: "
        f"its {len(forged.images)} images are files of that directory"
    )
    opened = KitPackage.open(OUTPUT)
    if opened.kit_refs != forged.kit_refs:
        raise SystemExit("error: the package opened holds other kits")
    if opened.compiled_api != client.health.api_version or not opened.suits(client):
        raise SystemExit("error: the package opened does not suit the daemon")
    print(
        f"opened again from it, without forging: {len(opened.kit_refs)} kits, for the API "
        f"{opened.compiled_api} the daemon speaks"
    )

    # A package saved once gives its base kit to another composition: `forge_over_base` takes
    # the base kit of the package alone, its first kit, without pulling its image again, and
    # leaves its other kits out; the JSON mixin, named as `sbx create --kit` takes it
    # (`KitRef.mixin`), comes after it. (`forge_over` would keep every kit of the package.)
    json_mixin = Mixin.from_ref(KitRef.mixin(str(JSON_MIXIN)))
    reused = await forge.forge_over_base(saved, [json_mixin], REUSED)
    if reused.kit_refs != [saved.kit_refs[0], json_mixin.reference]:
        raise SystemExit(f"error: the base kit composed again holds {reused.kit_refs}")
    print(f"the base kit of the package composed again: {', '.join(reused.kit_refs)}")


def images_outside(package: KitPackage, directory: Path) -> list[str]:
    """The images of `package` that are not files of `directory`."""
    return [
        image.reference or "(no reference)"
        for image in package.images
        if image.path is None
        or not Path(image.path).resolve().is_relative_to(directory)
        or not Path(image.path).is_file()
    ]


def references(package: KitPackage) -> list[str | None]:
    """The references of the images of `package`, in order."""
    return [image.reference for image in package.images]


if __name__ == "__main__":
    # `fastsandbox.run` runs `main` on an event loop of its own; Ctrl-C cancels it, and the
    # `async with` blocks above remove what the example created on the way out.
    fastsandbox.run(main())
