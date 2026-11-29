"""A sandbox spec: written as the crate writes it, its JSON form, and its checks."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr

import fastsandbox
from fastsandbox import Agent, Keys, KeySpec, KitDescriptor, McpServer, Mixin, SandboxSpec
from fastsandbox.exceptions import InvalidKitError, InvalidSpecError, KitForgeError
from fastsandbox.models import Workspace
from fastsandbox.testing import FakeDaemon


def claude_spec() -> SandboxSpec:
    """A spec that names something of every field."""
    return (
        SandboxSpec.agent(Agent.CLAUDE)
        .with_arg("model", "claude-haiku-5-5")
        .with_workspace("/srv/project")
        .with_mount(Workspace(dir="/srv/data", read_only=True, target="/data"))
        .with_network_deny("*.pastebin.com")
        .with_http_allow(["api.github.com"], ["GET"], "/repos/**")
        .with_key(KeySpec.for_service("ANTHROPIC_API_KEY", "anthropic"))
        .with_mcp(McpServer.host("tools", 47813))
        .with_env("MODE", "ci")
        .with_cpus(2)
        .with_memory("4g")
        .keep_on_failure()
    )


FORM: dict[str, Any] = {
    "agent": "claude",
    "args": {"model": "claude-haiku-5-5"},
    "workspace": {"mount": "/srv/project"},
    "mounts": [{"dir": "/srv/data", "read_only": True, "at": "/data"}],
    "network": {
        "deny": ["*.pastebin.com"],
        "http_allow": [{"hosts": ["api.github.com"], "methods": ["GET"], "path": "/repos/**"}],
    },
    "keys": [{"env": "ANTHROPIC_API_KEY", "service": "anthropic"}],
    "mcp": [{"kind": "host", "name": "tools", "port": 47813}],
    "env": {"MODE": "ci"},
    "resources": {"cpus": 2, "memory": "4g"},
    "keep_on_failure": True,
}
"""The JSON form of `claude_spec()`, as the crate writes it."""


def test_a_spec_has_the_json_form_of_the_crate() -> None:
    spec = claude_spec()
    assert spec.to_json() == FORM
    assert SandboxSpec.from_json(FORM) == spec
    assert hash(SandboxSpec.from_json(FORM)) == hash(spec)
    assert "pastebin" in repr(spec)


def test_a_spec_composes_mixins_clones_its_workspace_and_allows_hosts() -> None:
    acme = Mixin(
        reference="/kits/acme-tools",
        descriptor=KitDescriptor.mixin("Acme").with_network_allow("a.example.com:443"),
    )
    spec = (
        SandboxSpec.agent(Agent.CLAUDE)
        .with_mixin(acme)
        .with_mixin_dir("/srv/kits/other")
        .with_cloned_workspace("/srv/project")
        .with_network_allow("pypi.org", "*.pythonhosted.org")
    )
    form = spec.to_json()
    # The mixins in the order given: one written in Python, then one read from its directory.
    assert form["mixins"] == [acme.to_json(), {"dir": "/srv/kits/other"}]
    assert form["workspace"] == {"clone": "/srv/project"}
    assert form["network"] == {"allow": ["pypi.org", "*.pythonhosted.org"]}
    assert SandboxSpec.from_json(form) == spec


def test_a_form_with_an_unknown_field_is_refused() -> None:
    with pytest.raises(InvalidSpecError, match="unknown field"):
        SandboxSpec.from_json({"agent": "claude", "volumes": []})
    with pytest.raises(InvalidKitError, match="not an agent sbx knows"):
        SandboxSpec.agent("acme")


def test_the_keys_of_an_agent_are_those_of_its_profile() -> None:
    spec = SandboxSpec.agent(Agent.CODEX).with_agent_keys()
    assert spec.to_json()["keys"] == [
        {"env": "OPENAI_API_KEY", "service": "openai", "optional": True},
        {"env": "CODEX_API_KEY", "service": "openai", "optional": True},
    ]
    # Nothing for a published base kit, whose agent is known once it is forged.
    assert "keys" not in SandboxSpec.base("docker.io/acme/kit:1").with_agent_keys().to_json()


def test_the_keys_of_an_agent_whatever_the_base_kit() -> None:
    claude = {"env": "ANTHROPIC_API_KEY", "service": "anthropic", "optional": True}
    # A published base kit or a package names no agent: the program gives it.
    assert "keys" not in SandboxSpec.package("/srv/kits/claude").with_agent_keys().to_json()
    spec = SandboxSpec.package("/srv/kits/claude").with_keys_of(Agent.CLAUDE)
    assert spec.to_json()["keys"] == [claude]
    # A variable the spec already gives a key keeps it.
    mine = KeySpec.for_service("ANTHROPIC_API_KEY", "anthropic")
    spec = SandboxSpec.base("docker.io/sbx/claude:latest").with_key(mine).with_keys_of("claude")
    assert spec.to_json()["keys"] == [mine.to_json()]
    with pytest.raises(InvalidKitError, match="not an agent sbx knows"):
        SandboxSpec.base("docker.io/sbx/shell:latest").with_keys_of("acme")


def test_a_key_has_the_json_form_of_the_crate() -> None:
    key = KeySpec.for_hosts("ACME_TOKEN", ["api.acme.example"]).optional()
    assert key.to_json() == {"env": "ACME_TOKEN", "hosts": ["api.acme.example"], "optional": True}
    assert KeySpec.from_json(key.to_json()) == key
    assert KeySpec.for_service("ANTHROPIC_API_KEY", "anthropic").to_json() == {
        "env": "ANTHROPIC_API_KEY",
        "service": "anthropic",
    }


def test_the_values_of_the_keys_are_checked_against_the_spec() -> None:
    spec = SandboxSpec.agent(Agent.CLAUDE).with_key(
        KeySpec.for_service("ANTHROPIC_API_KEY", "anthropic")
    )
    spec.check_keys(Keys({"ANTHROPIC_API_KEY": "a dummy key"}))
    with pytest.raises(InvalidSpecError, match="given no value at launch"):
        spec.check_keys(Keys())
    with pytest.raises(InvalidSpecError, match="which no key of the spec reads"):
        spec.check_keys(Keys({"ANTHROPIC_API_KEY": "a dummy key", "ANTHROPIC_KEY": "a typo"}))
    # An optional key does without a value.
    SandboxSpec.agent(Agent.OPENCODE).with_agent_keys().check_keys(Keys())


def test_the_values_of_the_keys_may_be_held_as_secret_strings() -> None:
    spec = SandboxSpec.agent(Agent.CLAUDE).with_key(
        KeySpec.for_service("ANTHROPIC_API_KEY", "anthropic")
    )
    keys = Keys({"ANTHROPIC_API_KEY": SecretStr("dummy-key")})
    spec.check_keys(keys)
    assert keys.envs == ["ANTHROPIC_API_KEY"]
    assert Keys().with_key("ANTHROPIC_API_KEY", SecretStr("dummy-key")).envs == keys.envs
    assert "dummy" not in repr(keys)


def test_the_values_of_the_keys_are_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "a dummy key")
    monkeypatch.setenv("CODEX_API_KEY", "")
    keys = Keys.from_env(SandboxSpec.agent(Agent.CODEX).with_agent_keys())
    assert keys.envs == ["OPENAI_API_KEY"]
    assert "dummy" not in repr(keys)
    assert keys.with_key("CODEX_API_KEY", "another").envs == ["CODEX_API_KEY", "OPENAI_API_KEY"]


@pytest.mark.parametrize(
    ("spec", "rule"),
    [
        (SandboxSpec.agent(Agent.SHELL).with_workspace("project"), "is not an absolute path"),
        (SandboxSpec.agent(Agent.SHELL).with_network_deny("https://x.example"), "network.deny"),
        (
            SandboxSpec.agent(Agent.SHELL)
            .with_key(KeySpec.for_hosts("ACME_TOKEN", ["api.acme.example"]))
            .with_network_deny("*.acme.example"),
            "where the key ACME_TOKEN goes",
        ),
        (SandboxSpec.agent(Agent.SHELL).with_env("1BAD", "x"), "not the name of an environment"),
        (
            SandboxSpec.base("docker.io/acme/kit:1").with_mcp(McpServer.host("tools", 1)),
            "mcp: MCP servers are registered in an agent",
        ),
        (
            SandboxSpec.agent(Agent.SHELL).with_http_deny(["example.com"], [], "/**"),
            "names no method",
        ),
    ],
    ids=["relative", "host", "reach", "variable", "mcp", "method"],
)
async def test_a_spec_that_breaks_a_rule_is_refused_before_anything_is_created(
    client: fastsandbox.Client, spec: SandboxSpec, rule: str
) -> None:
    with pytest.raises(InvalidSpecError, match=rule):
        await spec.check(client)


async def test_further_mounts_need_a_workspace(client: fastsandbox.Client) -> None:
    data = Workspace(dir="/srv/data", read_only=True)
    spec = SandboxSpec.base("docker.io/sbx/shell:latest").with_mount(data)
    # The daemon refuses further mounts without a primary workspace: the spec does first.
    with pytest.raises(InvalidSpecError, match="mounts: further mounts need a workspace"):
        await spec.check(client)
    await spec.with_workspace("/srv/project").check(client)


async def test_a_spec_is_checked_against_the_kit_policy_of_the_daemon(
    client: fastsandbox.Client, daemon: FakeDaemon
) -> None:
    await SandboxSpec.agent(Agent.CLAUDE).with_network_deny("*.pastebin.com").check(client)
    daemon.settings["kit.requireSignature"] = True
    with pytest.raises(KitForgeError, match="signed kits"):
        await SandboxSpec.agent(Agent.SHELL).check(client)
    assert daemon.requests_to("POST", "/docker/images/create") == []
