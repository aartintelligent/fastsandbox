"""The kit packages, and the agent their kits describe."""

from __future__ import annotations

from pathlib import Path

import pytest

import fastsandbox
from fastsandbox import Kit, KitAgent, KitDescriptor, KitForge, KitPackage, LifecycleStep, Mixin
from fastsandbox.kits import default_cache_dir
from fastsandbox.models import CreateRequest, PackageImage
from fastsandbox.testing import FakeDaemon, Request, Response, fake_package

ARTIFACT = {
    "manifest": {
        "name": "claude",
        "displayName": "Claude Code",
        "binary": "claude",
        "runOptions": ["--yolo"],
    },
    "caps": {"network": {"allow": ["api.anthropic.com:443"]}},
}
"""A kit artifact that describes an agent."""


def test_the_agent_of_a_kit_artifact() -> None:
    agent = KitAgent.from_artifact(ARTIFACT)
    assert agent is not None
    assert agent.name == "claude"
    assert agent.display_name == "Claude Code"
    assert agent.binary == "claude"
    assert agent.run_options == ["--yolo"]
    assert agent.network == ["api.anthropic.com:443"]
    assert agent.command("-p", "hello") == ["claude", "--yolo", "-p", "hello"]
    assert repr(agent) == "KitAgent(name='claude')"


def test_an_artifact_without_a_manifest_describes_no_agent() -> None:
    assert KitAgent.from_artifact({}) is None


async def test_a_package_creates_its_sandbox(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    created = await package.create(client, "job-1")
    assert created.name == "job-1"
    assert "job-1" in daemon.sandboxes


async def test_a_package_installs_its_kits_into_a_running_sandbox(
    client: fastsandbox.Client, tmp_path: Path
) -> None:
    package = fake_package(tmp_path / "shell")
    async with client.create("job-1", kit=package) as sandbox, sandbox.running():
        # The package has no image: nothing to install.
        assert await package.install_into(sandbox) == 0


async def test_a_package_is_added_to_a_sandbox_by_swapping_its_container(
    client: fastsandbox.Client, daemon: FakeDaemon, package: KitPackage
) -> None:
    @daemon.route("POST", "/sandbox/{name}/swap-container")
    def swap(request: Request) -> Response:
        # As the daemon answers: the container committed, then made again with the kits.
        answer = {"committed_image_id": "sha256:1", "container_id": "c2", "docker_name": "job-1"}
        return Response(201, answer)

    async with client.create("job-1", kit=package) as sandbox, sandbox.running():
        outcome = await package.add_to(sandbox)
    assert outcome.container_id == "c2"
    (sent,) = daemon.requests_to("POST", "/sandbox/{name}/swap-container")
    assert sent.json()["kit_refs"] == package.kit_refs


def test_the_cache_directory_follows_its_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FASTSANDBOX_KIT_CACHE", str(tmp_path / "kits"))
    assert default_cache_dir() == tmp_path / "kits"
    monkeypatch.delenv("FASTSANDBOX_KIT_CACHE")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert default_cache_dir() == tmp_path / "cache" / "fastsandbox" / "kits"


def test_a_package_is_saved_into_a_directory(package: KitPackage, tmp_path: Path) -> None:
    saved = package.save(tmp_path / "saved")
    assert saved.dir == tmp_path / "saved"
    assert saved.kit_refs == package.kit_refs
    assert KitPackage.open(tmp_path / "saved").kit_refs == package.kit_refs


async def test_a_package_is_assembled_by_hand_from_its_request_and_its_images(
    client: fastsandbox.Client,
) -> None:
    tools = Mixin(
        reference="/kits/tools",
        descriptor=KitDescriptor.mixin("Tools").with_install(LifecycleStep(command="true")),
    )
    # A mixin forged in Python has a source image, held in memory.
    forged = await KitForge(client).forge(Kit(base="shell", mixins=(tools,)))
    assert forged.images
    images = []
    for index, image in enumerate(forged.images):
        archive = forged.image_archive(index)
        assert image.path is None
        assert image.size == len(archive) > 0
        assert image.reference is not None
        images.append(PackageImage.in_memory(image.reference, archive))
    # The request assembled from its parts, as a forger assembles it, is the one of the package.
    assert forged.agent is not None
    template = CreateRequest.for_agent("{{name}}", forged.agent.name).model_copy(
        update={"kits": forged.kit_refs, "kit_artifacts": forged.kit_artifacts}
    )
    assert template == forged.request("{{name}}")
    package = KitPackage.in_memory(template, images)
    assert package.dir is None
    assert package.request("job-1") == forged.request("job-1")
    assert [image.size for image in package.images] == [image.size for image in forged.images]
    assert package.image_archive(0) == forged.image_archive(0)
    with pytest.raises(IndexError):
        package.image_archive(len(images))
    # A template as JSON, and metadata, are taken too.
    assert KitPackage.in_memory(template.model_dump(mode="json"), [], {"note": "x"}).kit_refs


def test_a_package_by_hand_needs_the_archives_of_its_images(package: KitPackage) -> None:
    listed = PackageImage(reference="sbx-kit-src:spec-0", size=3)
    with pytest.raises(ValueError, match=r"PackageImage\.in_memory"):
        KitPackage.in_memory(package.request("{{name}}"), [listed])
    request = CreateRequest.for_agent("{{name}}", "shell")
    assert request.pull_policy == "missing"
    assert (request.kits, request.kit_artifacts) == ([], [])
    assert KitPackage.in_memory(request, []).request("job-1").name == "job-1"
