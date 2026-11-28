"""The kit cache: kits forged in memory, kept in a directory, or compiled by the CLI."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import fastsandbox
from fastsandbox import Kit, KitCache, KitDescriptor, KitPackage, LifecycleStep, Mixin
from fastsandbox.kits import default_cache_dir
from fastsandbox.testing import FakeDaemon, fake_package

if TYPE_CHECKING:
    from tests.conftest import FakeSbx

PULL = ("POST", "/docker/images/create")


def tools(index: int, *, reference: str | None = None) -> Mixin:
    """A mixin written in Python, told apart by `index`."""
    install = LifecycleStep(command=f"echo {index} > /tmp/tools")
    return Mixin(
        reference=reference or f"/kits/tools-{index}",
        descriptor=KitDescriptor.mixin(f"Tools {index}").with_install(install),
    )


async def test_kits_are_forged_once_and_kept_in_memory(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    cache = KitCache()
    assert cache.directory is None
    first = await cache.package(client, "shell")
    assert first.dir is None
    again = await cache.package(client, Kit(base="shell"))
    assert again.kit_refs == first.kit_refs
    assert len(daemon.requests_to(*PULL)) == 1
    assert "memory" in repr(cache)


async def test_a_directory_keeps_the_packages_for_later_caches(
    client: fastsandbox.Client, daemon: FakeDaemon, tmp_path: Path
) -> None:
    forged = await KitCache(tmp_path).package(client, "shell")
    assert forged.dir is not None
    assert forged.dir.parent == tmp_path
    again = await KitCache(tmp_path).package(client, "shell")
    assert again.dir == forged.dir
    assert len(daemon.requests_to(*PULL)) == 1


async def test_a_mixin_changed_is_another_composition(
    client: fastsandbox.Client, daemon: FakeDaemon, tmp_path: Path
) -> None:
    cache = KitCache(tmp_path)
    before = await cache.package(client, Kit(mixins=(tools(1, reference="/kits/tools"),)))
    after = await cache.package(client, Kit(mixins=(tools(2, reference="/kits/tools"),)))
    assert before.dir != after.dir
    assert len(daemon.requests_to(*PULL)) == 2


async def test_kits_forged_at_once_each_get_their_package(
    client: fastsandbox.Client, tmp_path: Path
) -> None:
    # The tag of the base holds a dot: the packages are staged apart all the same.
    kits = [Kit(base="docker.io/sbx/shell:1.2", mixins=(tools(index),)) for index in range(6)]
    packages = await asyncio.gather(*(KitCache(tmp_path).package(client, kit) for kit in kits))
    for index, package in enumerate(packages):
        assert package.dir is not None
        assert KitPackage.open(package.dir).kit_refs[1:] == [tools(index).reference]


async def test_a_composition_is_forged_once_for_callers_at_once(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    cache = KitCache()
    first, second = await asyncio.gather(
        cache.package(client, "shell"), cache.package(client, "shell")
    )
    assert first.kit_refs == second.kit_refs
    assert len(daemon.requests_to(*PULL)) == 1


def test_a_cache_serves_one_event_loop_after_another(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FASTSANDBOX_KIT_CACHE", raising=False)
    cache = KitCache()

    async def forge() -> int:
        async with FakeDaemon() as daemon:
            client = await fastsandbox.connect(daemon.socket_path)
            await cache.package(client, "shell")
            return len(daemon.requests_to(*PULL))

    # The second loop takes the package the first one forged: it suits the same daemon.
    assert [asyncio.run(forge()) for _ in range(2)] == [1, 0]


async def test_a_refreshed_kit_is_forged_again(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    cache = KitCache()
    await cache.package(client, "shell")
    await cache.refresh(client, "shell")
    assert len(daemon.requests_to(*PULL)) == 2


async def test_a_package_suits_the_daemon_it_was_made_for(
    client: fastsandbox.Client, tmp_path: Path
) -> None:
    assert fake_package(tmp_path / "compiled").suits(client)
    assert not fake_package(tmp_path / "stale", sbx_version="v0.1.0").suits(client)
    forged = await KitCache().package(client, "shell")
    assert forged.compiled_with is None
    assert forged.suits(client)


def test_the_environment_names_the_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FASTSANDBOX_KIT_CACHE", str(tmp_path))
    assert KitCache().directory == tmp_path
    assert KitCache.default() is KitCache.default()
    assert KitCache.default().directory == tmp_path
    monkeypatch.delenv("FASTSANDBOX_KIT_CACHE")
    assert KitCache.default().directory is None


def test_a_cache_that_compiles_with_the_cli_keeps_its_packages_on_disk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FASTSANDBOX_KIT_CACHE", raising=False)
    cache = KitCache(sbx="sbx")
    assert cache.directory == default_cache_dir()
    assert "sbx='sbx'" in repr(cache)


async def test_a_cache_given_the_cli_compiles_into_its_directory(
    client: fastsandbox.Client, daemon: FakeDaemon, fake_sbx: FakeSbx, tmp_path: Path
) -> None:
    mixin = tools(1).save(tmp_path / "mixins" / "tools")
    kit = Kit(base="shell", mixins=(mixin.reference,), args={"model": "fast"})
    cache = KitCache(tmp_path / "kits", sbx=fake_sbx.path, timeout=60)
    package = await cache.package(client, kit)
    assert package.dir is not None
    assert package.dir.parent == tmp_path / "kits"
    assert package.compiled_with == client.health.version
    assert package.kit_refs == ["docker.io/sbx/shell:latest", mixin.reference]
    again = await cache.package(client, kit)
    assert again.dir == package.dir
    [run] = fake_sbx.runs
    assert (run["base"], run["mixins"], run["args"]) == ("shell", [mixin.reference], kit.args)
    # The throw-away sandbox of the compilation is gone.
    assert daemon.sandboxes == {}


async def test_the_packages_the_cli_compiles_are_kept_apart_from_those_forged(
    client: fastsandbox.Client, fake_sbx: FakeSbx, tmp_path: Path
) -> None:
    forged = await KitCache(tmp_path).package(client, "shell")
    compiled = await KitCache(tmp_path, sbx=fake_sbx.path).package(client, "shell")
    assert forged.compiled_with is None
    assert compiled.compiled_with == client.health.version
    assert compiled.dir != forged.dir
    await KitCache(tmp_path, sbx=fake_sbx.path).refresh(client, "shell")
    assert len(fake_sbx.runs) == 2


async def test_clients_share_the_cache_of_the_process(client: fastsandbox.Client) -> None:
    other = fastsandbox.Client(client.native)
    assert client.kits is other.kits is KitCache.default()
