"""The lines of the stream of a creation, read as the daemon sends them."""

from __future__ import annotations

import json

import pytest

from fastsandbox.exceptions import ProtocolError
from fastsandbox.models import (
    CreateFailure,
    CreateProgress,
    CreateResult,
    CreateUnknown,
    parse_create_event,
)


def test_each_line_of_a_creation_is_an_event() -> None:
    progress = parse_create_event('{"progress": "   pulling the kit image\\n"}')
    assert isinstance(progress, CreateProgress)
    assert progress.message == "   pulling the kit image"
    # A failure comes as a line, the daemon answering HTTP 200.
    failure = parse_create_event('{"error": "image is not cached locally"}')
    assert isinstance(failure, CreateFailure)
    assert failure.message == "image is not cached locally"
    created = {"id": "1", "name": "job-1", "agent": "shell", "status": "running"}
    result = parse_create_event(json.dumps({"result": created}))
    assert isinstance(result, CreateResult)
    assert result.created.name == "job-1"
    unknown = parse_create_event('{"phase": "kits"}')
    assert isinstance(unknown, CreateUnknown)


def test_a_blank_line_is_no_event_and_a_line_not_json_is_refused() -> None:
    assert parse_create_event("  \n") is None
    with pytest.raises(ProtocolError):
        parse_create_event("not json")
