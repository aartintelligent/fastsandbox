"""`docs_src/agents/network_audit.py`: its declaration and its rules, and a run against the fake
daemon, whose handler plays the agent; the fake keeps no activity log, so the test answers it
as the daemon does."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from fastsandbox import Network
from fastsandbox.models import ExecOutput
from fastsandbox.testing import FakeDaemon, Request, Response


def test_upgrade_has_its_rules(load_example: Callable[[str], ModuleType]) -> None:
    module = load_example("agents/network_audit.py")
    task = module.app.get_task("upgrade")
    assert task.agent is not None
    assert task.agent == "claude"
    assert task.network == module.NEEDS | Network.deny("example.org")
    assert task.network.allowed == ("pypi.org", "files.pythonhosted.org")
    assert [rule.hosts for rule in task.network.http_allowed] == [("api.github.com",)]
    assert task.network.denied == ("example.org",)
    assert task.input_schema["required"] == ["repo", "package"]
    assert set(task.output_schema["properties"]) == {"ok", "reached", "refused"}


async def test_upgrade_reports_what_its_sandbox_reached(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    monkeypatch: pytest.MonkeyPatch,
    repo: Path,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-key")

    @fake_environment.route("GET", "/policy/network/log")
    def log(request: Request) -> Response:
        # The log of the daemon covers every sandbox: the run's, and another one.
        (run,) = fake_environment.sandboxes
        allowed = [
            {"host": "api.anthropic.com:443", "vm_name": run, "count_since": 12},
            {"host": "pypi.org:443", "vm_name": run, "count_since": 3},
            {"host": "github.com:443", "vm_name": "another-sandbox", "count_since": 1},
        ]
        blocked = [
            {"host": "example.org:443", "vm_name": run, "count_since": 2},
            {"host": "tracker.example:443", "vm_name": "another-sandbox", "count_since": 5},
        ]
        return Response(200, {"allowed_hosts": allowed, "blocked_hosts": blocked})

    said = json.dumps({"type": "result", "result": "Upgraded."})
    fake_environment.on_exec(lambda sandbox, cmd: ExecOutput(exit_code=0, stdout=said))

    app = load_example("agents/network_audit.py").app
    outcome = await app.run("upgrade", repo=repo, package="requests")
    assert outcome.model_dump() == {
        "ok": True,
        "reached": ["api.anthropic.com:443", "pypi.org:443"],
        "refused": ["example.org:443"],
    }
    (prompt,) = fake_environment.requests_to("POST", "/sandbox/{name}/exec/attach")
    assert prompt.json()["cmd"][3] == "Upgrade requests to its latest version and fix what breaks."
    # The log is read once the agent is done.
    paths = [request.path for request in fake_environment.requests]
    assert paths.index("/policy/network/log") > paths.index(prompt.path)
    # The hosts go with the kit of the sandbox; the HTTP rule is applied for the sandbox.
    create = fake_environment.requests_to("POST", "/sandbox")[0].json()
    network = create["kit_artifacts"][create["kits"].index("/kits/docker-sandbox-network")]
    assert network["caps"]["network"] == {
        "allow": ["pypi.org", "files.pythonhosted.org"],
        "deny": ["example.org"],
    }
    (http,) = fake_environment.requests_to("POST", "/policy/network/rules")[0].json()["actions"]
    assert (http["action"], http["resources"], http["methods"]) == (
        "http-allow",
        ["api.github.com"],
        ["GET"],
    )
    assert http["sandbox_id"] == create["name"]
    assert fake_environment.sandboxes == {}
