"""Kits named as the `sbx` CLI names them: `KitRef`."""

from __future__ import annotations

from pathlib import Path

import pytest

from fastsandbox import Agent, Kit, KitDescriptor, KitRef, LifecycleStep, Mixin
from fastsandbox.exceptions import InvalidKitError


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        ("claude", "agent", "claude"),
        ("ghcr.io/acme/kit:1", "image", "ghcr.io/acme/kit:1"),
        ("oci://registry.example.com/kit:1", "image", "registry.example.com/kit:1"),
        ("./my-kit", "local", "./my-kit"),
        (
            "git+https://example.com/acme/kits.git#ref=v1",
            "git",
            "git+https://example.com/acme/kits.git#ref=v1",
        ),
    ],
)
def test_a_base_kit_is_read_as_the_cli_reads_it(text: str, kind: str, value: str) -> None:
    kit = KitRef.base(text)
    assert (kit.kind, kit.value) == (kind, value)
    assert str(kit) == value


def test_an_agent_kit_names_its_agent() -> None:
    assert KitRef.base("claude").agent is Agent.CLAUDE
    assert KitRef.base("ghcr.io/acme/kit:1").agent is None
    # The path of the home directory is expanded, as the CLI does.
    assert KitRef.base("~/kits/acme").value == str(Path.home() / "kits" / "acme")


def test_a_name_without_a_slash_must_be_an_agent() -> None:
    with pytest.raises(InvalidKitError, match="unknown agent"):
        KitRef.base("acme")
    with pytest.raises(InvalidKitError):
        KitRef.base("")


def test_a_mixin_is_read_as_sbx_create_kit_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = Mixin(
        reference="/kits/tools",
        descriptor=KitDescriptor.mixin("Tools").with_install(LifecycleStep(command="true")),
    )
    tools.save(tmp_path / "tools")
    monkeypatch.chdir(tmp_path)
    # A name of a directory of the working directory is that directory.
    local = KitRef.mixin("tools")
    assert local.kind == "local"
    assert Mixin.from_ref(local).descriptor == tools.descriptor
    # A name with a slash that names no directory is an image, which only the CLI resolves.
    assert KitRef.mixin("acme/tools:1").kind == "image"
    with pytest.raises(InvalidKitError):
        KitRef.mixin("none")


def test_a_kit_ref_is_a_composition_of_its_base_kit() -> None:
    assert Kit.of(KitRef.base("claude")) == Kit(base="claude")
