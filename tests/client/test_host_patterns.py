"""The hosts a network rule names, checked as the CLI checks them: `HostPattern`."""

from __future__ import annotations

import pytest

from fastsandbox import InvalidHostPatternError
from fastsandbox.models import HostPattern, RuleChange


@pytest.mark.parametrize(
    "pattern",
    [
        "example.com",
        "*.githubusercontent.com",
        "**.example.com:443",
        "10.0.0.0/8",
        "[2001:db8::1]:443",
        "**",
    ],
)
def test_a_host_pattern_is_the_text_itself(pattern: str) -> None:
    host = HostPattern(pattern)
    assert host == pattern
    assert isinstance(host, str)
    assert HostPattern.parse(pattern) == host
    # It goes wherever a host does.
    assert RuleChange.allow(host).resources == [pattern]


@pytest.mark.parametrize(
    ("pattern", "reason"),
    [
        ("https://api.github.com", "a host, not a URL"),
        ("", "empty"),
        ("*", "a bare *"),
        ("a b", "space"),
    ],
)
def test_a_text_that_names_no_host_is_refused_with_its_reason(pattern: str, reason: str) -> None:
    with pytest.raises(InvalidHostPatternError) as refused:
        HostPattern(pattern)
    assert refused.value.pattern == pattern
    assert refused.value.reason is not None
    assert reason in refused.value.reason
    # A `ValueError`, as a program checking its inputs catches one.
    assert isinstance(refused.value, ValueError)
