"""A sandbox launched from its spec, against the daemon."""

from __future__ import annotations

import pytest

import fastsandbox
from fastsandbox import Agent, Keys, KeySpec, SandboxSpec
from fastsandbox.exceptions import NotFoundError


async def test_a_spec_is_launched_then_removed_with_its_rules_and_key(
    client: fastsandbox.Client,
) -> None:
    spec = (
        SandboxSpec.agent(Agent.SHELL)
        .with_network_deny("example.org")
        .with_http_deny(["api.github.com"], ["DELETE"])
        # A dummy key, for a host of no service: the sandbox holds its placeholder alone.
        .with_key(KeySpec.for_hosts("LIVE_TOKEN", ["api.example.com"]))
        .with_env("LIVE_MODE", "blueprint")
    )
    await spec.check(client)
    name = fastsandbox.unique_name("live-blueprint")
    async with spec.launch(client, name, Keys({"LIVE_TOKEN": "a-dummy-key"})) as lease:
        sandbox = lease.sandbox
        mode = await sandbox.exec(["printenv", "LIVE_MODE"], check=True)
        assert mode.stdout.strip() == "blueprint"
        placeholder = await sandbox.exec(["printenv", "LIVE_TOKEN"], check=True)
        assert placeholder.stdout.strip().startswith("sbx-cs-")
        assert "a-dummy-key" not in placeholder.stdout
        report = lease.report
        assert report.kits[-1] == "/kits/docker-sandbox-network"
        assert [(key.env, key.hosts) for key in report.keys] == [
            ("LIVE_TOKEN", ["api.example.com"])
        ]
        assert [rule.methods for rule in report.network.http_deny] == [["DELETE"]]
    # The sandbox the launch created is removed, with its rules.
    with pytest.raises(NotFoundError):
        await client.sandbox(name).inspect()
    rules = await client.policy.rules()
    assert not [rule for rule in rules.rules if rule.applies_to == name]
