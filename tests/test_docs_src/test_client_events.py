"""`docs_src/client/events.py`: the fake daemon publishes no event, so the test answers the event
stream with events in the shape of the daemon; `tests/live/` sees those of a real creation."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType

import pytest

from fastsandbox.testing import FakeDaemon, Request, Response


def lifecycle(seq: int, action: str, sandbox: str) -> dict[str, object]:
    """A `sandbox.lifecycle` event of the sandbox `sandbox`."""
    return {
        "id": f"{sandbox}-{seq}",
        "type": "sandbox.lifecycle",
        "action": action,
        "timestamp": "2026-11-29T10:00:00Z",
        "sandbox_name": sandbox,
        "seq": seq,
    }


async def test_events(
    fake_environment: FakeDaemon,
    load_example: Callable[[str], ModuleType],
    capsys: pytest.CaptureFixture[str],
) -> None:
    @fake_environment.route("GET", "/events")
    def stream(request: Request) -> Response:
        # The state replayed, the `sync` event, then the live events, the stream held open as
        # the daemon holds it.
        return Response(
            200,
            lines=[
                lifecycle(1, "created", "earlier"),
                {"id": "sync", "type": "sync", "action": "complete"},
                lifecycle(1, "created", "docs-events"),
                {"id": "ports", "type": "sandbox.ports", "action": "published"},
                lifecycle(2, "started", "docs-events"),
                lifecycle(3, "deleted", "docs-events"),
            ],
            hold=True,
        )

    await load_example("client/events.py").main()
    # The replayed state is skipped, and the events of another kind are left out.
    assert capsys.readouterr().out == (
        "created docs-events\nstarted docs-events\ndeleted docs-events\n"
    )
    assert len(fake_environment.requests_to("GET", "/events")) == 1
    assert len(fake_environment.requests_to("POST", "/sandbox")) == 1
    assert fake_environment.sandboxes == {}
