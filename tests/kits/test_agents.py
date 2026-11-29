"""The agents `sbx` knows and their profiles, as `docker-sandbox-kit` writes them."""

from __future__ import annotations

import pytest

from fastsandbox import Agent, AgentKey, FastSandbox, Headless, KitAgent, _native
from fastsandbox.exceptions import TaskError

KIT_AGENT = KitAgent.from_artifact(
    {"manifest": {"name": "claude", "binary": "claude", "runOptions": ["--yolo"]}}
)
"""The agent a claude kit declares: its program and the options of its sessions."""


def test_the_agents_are_those_of_the_crate() -> None:
    assert [agent.value for agent in Agent] == _native.agents()
    assert Agent("docker-agent") is Agent.DOCKER_AGENT


def test_each_agent_takes_the_keys_of_its_profile() -> None:
    assert Agent.CLAUDE.keys == (AgentKey("anthropic", ("ANTHROPIC_API_KEY",)),)
    assert Agent.CODEX.keys == (AgentKey("openai", ("OPENAI_API_KEY", "CODEX_API_KEY")),)
    assert len(Agent.OPENCODE.keys) == len(Agent.DOCKER_AGENT.keys) == 8
    assert Agent.KIRO.keys == Agent.SHELL.keys == ()
    assert Agent.KIRO.forwarded_env == ("KIRO_API_KEY",)
    assert Agent.CLAUDE.forwarded_env == ()


def test_an_agent_runs_a_prompt_with_the_program_and_options_of_its_kit() -> None:
    assert KIT_AGENT is not None
    assert Agent.CLAUDE.headless(KIT_AGENT, "Fix the tests") == Headless(
        ("claude", "--yolo", "-p", "Fix the tests", "--output-format", "stream-json", "--verbose"),
        "jsonl",
    )
    copilot = Agent.COPILOT.headless(KIT_AGENT, "Fix the tests")
    assert copilot is not None
    assert copilot.output == "text"
    assert Agent.SHELL.headless(KIT_AGENT, "Fix the tests") is None


@pytest.mark.parametrize("name", ["shell", "someone"])
def test_an_agent_task_runs_a_coding_agent(name: str) -> None:
    app = FastSandbox("ci")
    with pytest.raises(TaskError, match="unknown agent"):
        app.agent(name)
