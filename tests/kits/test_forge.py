"""Kits forged without the `sbx` CLI, against the published kits of the fake daemon."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import fastsandbox
from fastsandbox import (
    Kit,
    KitCompiler,
    KitDescriptor,
    KitForge,
    KitPackage,
    LifecycleStep,
    Mixin,
)
from fastsandbox.exceptions import (
    InvalidKitError,
    KitForgeError,
    OperationFailedError,
)
from fastsandbox.testing import FakeDaemon

if TYPE_CHECKING:
    from tests.conftest import FakeSbx

MIXIN = {
    "schemaVersion": "3",
    "kind": "mixin",
    "displayName": "Tools",
    "capabilities": [
        {
            "type": "com.docker.sandbox/lifecycle@1",
            "config": {"install": [{"command": "echo installed > /tmp/tools", "user": "agent"}]},
        }
    ],
}


def mixin(directory: Path, spec: str | None = None) -> Path:
    """A mixin directory whose `spec.yaml` is `spec`, the tools mixin in JSON by default."""
    directory.mkdir(parents=True)
    (directory / "spec.yaml").write_text(spec if spec is not None else json.dumps(MIXIN))
    return directory


async def test_the_shell_kit_is_forged_in_memory(client: fastsandbox.Client) -> None:
    package = await KitForge(client).forge("shell")
    assert package.dir is None
    assert package.compiled_with is None
    assert package.compiled_api == client.health.api_version
    assert package.kit_refs[0].startswith("docker.io/sbx/shell@sha256:")
    assert package.images == []
    assert package.agent is not None
    assert package.agent.binary == "bash"
    assert "memory" in repr(package)


async def test_an_agent_kit_carries_its_agent_and_its_hosts(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    package = await KitForge(client).forge(Kit(base="claude"))
    assert package.agent is not None
    assert package.agent.binary == "claude"
    assert package.agent.hosts() == ["api.anthropic.com"]
    # The capability the kit declares and the CLI does not support is left out, as by the CLI.
    artifact = package.kit_artifacts[0]
    effective = [capability["type"] for capability in artifact["v3Effective"]["capabilities"]]
    assert "com.docker.sandbox/open-url@1" not in effective
    assert artifact["v3Selection"]["skipped"][-1]["decisions"][0]["message"] == (
        "unsupported capability type com.docker.sandbox/open-url@1"
    )
    sandbox = await client.create("job-1", kit=package)
    assert sandbox.name == "job-1"
    assert daemon.sandboxes["job-1"]["request"]["kits"] == package.kit_refs


async def test_a_kit_is_forged_into_a_directory_when_given_one(
    client: fastsandbox.Client, tmp_path: Path
) -> None:
    output = tmp_path / "shell"
    package = await KitForge(client).forge("docker.io/sbx/shell:latest", output)
    assert package.dir == output
    assert KitPackage.open(output).kit_refs == package.kit_refs


async def test_the_images_of_a_package_on_disk_are_files_of_its_directory(
    client: fastsandbox.Client, tmp_path: Path
) -> None:
    tools = mixin(tmp_path / "tools")
    output = tmp_path / "package"
    package = await KitForge(client).forge(Kit(base="shell", mixins=(str(tools),)), output)
    for held in (package, KitPackage.open(output)):
        paths = [image.path for image in held.images]
        assert len(paths) == 1
        assert isinstance(paths[0], str)
        assert Path(paths[0]).is_relative_to(output)


async def test_mixins_are_read_from_their_directories(
    client: fastsandbox.Client, tmp_path: Path
) -> None:
    tools = mixin(tmp_path / "tools")
    package = await KitForge(client).forge(Kit(base="shell", mixins=(str(tools),)))
    assert len(package.kit_refs) == 2
    assert [image.path for image in package.images] == [None]
    assert package.images[0].reference is not None


async def test_a_mixin_in_yaml_is_refused_before_anything_is_sent(
    client: fastsandbox.Client, daemon: FakeDaemon, tmp_path: Path
) -> None:
    yaml = mixin(tmp_path / "yaml", 'schemaVersion: "3"\nkind: mixin\ndisplayName: YAML\n')
    with pytest.raises(InvalidKitError) as refused:
        await KitForge(client).forge(Kit(base="shell", mixins=(str(yaml),)))
    assert refused.value.kit is not None
    assert refused.value.reason
    assert daemon.requests_to("POST", "/docker/images/create") == []


async def test_an_argument_the_kit_does_not_declare_is_refused(client: fastsandbox.Client) -> None:
    with pytest.raises(InvalidKitError) as refused:
        await KitForge(client).forge(Kit(base="shell", args={"model": "fast"}))
    assert "model" in refused.value.message


async def test_kits_only_the_cli_builds_say_so(client: fastsandbox.Client, tmp_path: Path) -> None:
    local = tmp_path / "local-kit"
    local.mkdir()
    for base in (str(local), "git+https://github.com/acme/kit.git"):
        with pytest.raises(KitForgeError, match="the sbx CLI builds"):
            await KitForge(client).forge(base)
    for mixin_text in ("docker.io/acme/mixin:1", "git+https://github.com/acme/mixin.git"):
        with pytest.raises(InvalidKitError, match="the sbx CLI resolves"):
            await KitForge(client).forge(Kit(base="shell", mixins=(mixin_text,)))


async def test_a_name_without_a_slash_is_an_agent_whatever_the_working_directory_holds(
    client: fastsandbox.Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "shell").mkdir()
    monkeypatch.chdir(tmp_path)
    package = await KitForge(client).forge("shell")
    assert package.kit_refs[0].startswith("docker.io/sbx/shell@sha256:")
    with pytest.raises(InvalidKitError, match="unknown agent") as unknown:
        await KitForge(client).forge("acme")
    assert unknown.value.kit == "acme"


async def test_a_mixin_is_read_from_its_directory_as_the_cli_reads_it(
    client: fastsandbox.Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mixin(tmp_path / "tools")
    monkeypatch.chdir(tmp_path)
    # A text without a slash names a directory of the working directory.
    package = await KitForge(client).forge(Kit(base="shell", mixins=("tools",)))
    assert package.kit_refs[1:] == [str((tmp_path / "tools").resolve())]
    with pytest.raises(InvalidKitError, match="neither a path that exists nor an image"):
        await KitForge(client).forge(Kit(base="shell", mixins=("missing",)))
    with pytest.raises(InvalidKitError, match="not a directory"):
        await KitForge(client).forge(Kit(base="shell", mixins=("./missing",)))


async def test_a_kit_is_checked_before_it_is_forged(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    await KitForge(client).check(Kit(base="claude", args={"claude.model": "fast"}))
    with pytest.raises(InvalidKitError, match="no kit named codex is composed"):
        await KitForge(client).check(Kit(base="claude", args={"codex.model": "fast"}))
    daemon.settings["kit.requireSignature"] = True
    with pytest.raises(KitForgeError, match="signed kits"):
        await KitForge(client).check("shell")
    assert daemon.requests_to("POST", "/docker/images/create") == []


async def test_the_kit_policy_of_the_daemon_is_followed(
    client: fastsandbox.Client, daemon: FakeDaemon, tmp_path: Path
) -> None:
    daemon.settings["kit.allowLocalKits"] = False
    with pytest.raises(KitForgeError, match="local kits"):
        await KitForge(client).forge(Kit(base="shell", mixins=(str(mixin(tmp_path / "t")),)))
    daemon.settings["kit.requireSignature"] = True
    with pytest.raises(KitForgeError, match="signed kits"):
        await KitForge(client).forge("shell")


async def test_a_kit_the_daemon_cannot_pull_fails(client: fastsandbox.Client) -> None:
    with pytest.raises(OperationFailedError, match="pull access denied"):
        await KitForge(client).forge("codex")


async def test_mixins_are_forged_over_every_kit_of_a_package(
    client: fastsandbox.Client, daemon: FakeDaemon, fake_sbx: FakeSbx, tmp_path: Path
) -> None:
    # A package the CLI compiled with a mixin of its own, as for a mixin given by image or Git.
    compiled = await KitCompiler(client, sbx=fake_sbx.path).compile(
        "shell", tmp_path / "compiled", mixins=["./kits/other"]
    )
    tools = Mixin(
        reference="/kits/tools",
        descriptor=KitDescriptor.mixin("Tools").with_install(LifecycleStep(command="echo tools")),
    )
    forge = KitForge(client)
    package = await forge.forge_over(compiled, [tools])
    # Its kits are kept, base kit and mixin, and the mixin forged in Python comes after them.
    assert package.kit_refs == [*compiled.kit_refs, "/kits/tools"]
    assert len(package.kit_artifacts) == 3
    saved = await forge.forge_over(compiled, [tools], tmp_path / "forged")
    assert saved.dir == tmp_path / "forged"
    assert saved.kit_refs == package.kit_refs
    # Without a mixin there is nothing to forge: the package is launched as it is.
    with pytest.raises(KitForgeError, match="no mixin to forge"):
        await forge.forge_over(compiled)


async def test_mixins_are_forged_over_the_base_kit_of_a_package_alone(
    client: fastsandbox.Client, fake_sbx: FakeSbx, tmp_path: Path
) -> None:
    compiled = await KitCompiler(client, sbx=fake_sbx.path).compile(
        "shell", tmp_path / "compiled", mixins=["./kits/other"]
    )
    tools = Mixin(
        reference="/kits/tools",
        descriptor=KitDescriptor.mixin("Tools").with_install(LifecycleStep(command="echo tools")),
    )
    package = await KitForge(client).forge_over_base(compiled, [tools])
    # The base kit of the package, its mixin left out, then the mixin given.
    assert package.kit_refs == [compiled.kit_refs[0], "/kits/tools"]
    saved = await KitForge(client).forge_over_base(compiled, [tools], tmp_path / "forged")
    assert saved.dir == tmp_path / "forged"
    # It needs a mixin too: a package without mixins to add is launched as it is.
    with pytest.raises(KitForgeError, match="no mixin to forge"):
        await KitForge(client).forge_over_base(compiled)
