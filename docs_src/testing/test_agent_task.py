from pathlib import Path

import pytest

import fastsandbox
from fastsandbox import AgentRunner, FastSandbox
from fastsandbox.testing import FakeDaemon

app = FastSandbox("agents")


@app.agent("claude", timeout="15m")
async def show_command(agent: AgentRunner, prompt: str) -> list[str]:
    return agent.command(prompt)


async def test_show_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async with FakeDaemon() as daemon:
        monkeypatch.setenv(fastsandbox.SOCKET_ENV, str(daemon.socket_path))
        monkeypatch.setenv("FASTSANDBOX_KIT_CACHE", str(tmp_path / "kits"))
        monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key")

        command = await app.run("show_command", prompt="Explain this project")
        assert command[:3] == ["claude", "--dangerously-skip-permissions", "-p"]

        # The key goes to the proxy, for the host the kit declares for its service.
        [pushed] = [
            update.json()
            for update in daemon.requests_to("POST", "/sandbox/{name}/credentials")
            if update.json().get("custom_secrets")
        ]
        [secret] = pushed["custom_secrets"]
        assert secret["targets"] == ["api.anthropic.com"]
        # The sandbox holds a placeholder in its place.
        create = daemon.requests_to("POST", "/sandbox")[0].json()
        assert create["environment"]["ANTHROPIC_API_KEY"] != "dummy-key"
        assert daemon.sandboxes == {}
