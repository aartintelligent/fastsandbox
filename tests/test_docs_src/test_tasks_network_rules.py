"""`docs_src/tasks/network_rules.py`."""

from __future__ import annotations

import json
from collections.abc import Callable
from types import ModuleType

from fastsandbox.testing import FakeDaemon


async def test_network_rules(
    fake_environment: FakeDaemon, load_example: Callable[[str], ModuleType]
) -> None:
    app = load_example("tasks/network_rules.py").app
    await app.run("probe", url="https://pypi.org")
    create = fake_environment.requests_to("POST", "/sandbox")[0].json()
    # The host rules are the generated mixin of the kit, applied from the creation.
    rules = json.dumps(
        create["kit_artifacts"][create["kits"].index("/kits/docker-sandbox-network")]
    )
    assert all(host in rules for host in ("pypi.org", "files.pythonhosted.org", "example.org"))
    # The HTTP rule is applied once the sandbox runs, scoped to it.
    [change] = fake_environment.requests_to("POST", "/policy/network/rules")[0].json()["actions"]
    assert (change["action"], change["resources"], change["methods"]) == (
        "http-allow",
        ["api.github.com"],
        ["GET"],
    )
    assert change["sandbox_id"] == create["name"]
    assert fake_environment.sandboxes == {}
