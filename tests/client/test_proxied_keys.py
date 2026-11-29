"""API keys a sandbox uses without holding them, written by its proxy."""

from __future__ import annotations

import pytest
from pydantic import SecretStr

import fastsandbox
from fastsandbox import KitForge, ProxiedKey
from fastsandbox.exceptions import InvalidRequestError
from fastsandbox.testing import FakeDaemon


def test_a_key_holds_a_placeholder_and_never_shows_its_value() -> None:
    key = ProxiedKey("ACME_TOKEN", ["api.acme.example"], "a dummy key")
    assert key.env == "ACME_TOKEN"
    assert key.hosts == ["api.acme.example"]
    assert key.placeholder.startswith("sbx-cs-")
    assert key.placeholder != ProxiedKey("ACME_TOKEN", ["api.acme.example"], "x").placeholder
    assert "dummy" not in repr(key)
    with pytest.raises(InvalidRequestError, match="names no host"):
        ProxiedKey("ACME_TOKEN", [], "a dummy key")


async def test_a_key_of_a_service_goes_to_the_hosts_the_kits_declare(
    client: fastsandbox.Client, package: fastsandbox.KitPackage
) -> None:
    # The published claude kit of the fake declares the credential of `anthropic`.
    claude = await KitForge(client).forge("claude")
    key = ProxiedKey.for_service(claude, "anthropic", "ANTHROPIC_API_KEY", "a dummy key")
    assert key.hosts == ["api.anthropic.com"]
    with pytest.raises(InvalidRequestError, match="anthropic"):
        ProxiedKey.for_service(package, "anthropic", "ANTHROPIC_API_KEY", "a dummy key")


async def test_a_sandbox_is_given_the_placeholder_then_the_key(
    client: fastsandbox.Client, daemon: FakeDaemon, package: fastsandbox.KitPackage
) -> None:
    key = ProxiedKey("ACME_TOKEN", ["api.acme.example"], "a dummy key")
    request = package.request("job-1").with_proxied_key(key)
    async with client.create(kit=package, request=request) as sandbox:
        environment = daemon.sandboxes["job-1"]["request"]["environment"]
        assert environment == {"ACME_TOKEN": key.placeholder}
        await sandbox.push_proxied_keys(key)
        [secret] = daemon.requests_to("POST", "/sandbox/{name}/credentials")[-1].json()[
            "custom_secrets"
        ]
        assert (secret["env_name"], secret["sentinel"], secret["value"]) == (
            "ACME_TOKEN",
            key.placeholder,
            "a dummy key",
        )
        assert secret["targets"] == ["api.acme.example"]


async def test_a_key_held_as_a_secret_string_is_passed_on_as_it_is(
    client: fastsandbox.Client, daemon: FakeDaemon, package: fastsandbox.KitPackage
) -> None:
    held = SecretStr("a dummy key")
    key = ProxiedKey("ACME_TOKEN", ["api.acme.example"], held)
    request = package.request("job-1").with_proxied_key(key)
    async with client.create(kit=package, request=request) as sandbox:
        await sandbox.push_proxied_keys(key)
    [secret] = daemon.requests_to("POST", "/sandbox/{name}/credentials")[-1].json()[
        "custom_secrets"
    ]
    assert secret["value"] == "a dummy key"
    claude = await KitForge(client).forge("claude")
    assert ProxiedKey.for_service(claude, "anthropic", "ANTHROPIC_API_KEY", held).hosts == [
        "api.anthropic.com"
    ]
