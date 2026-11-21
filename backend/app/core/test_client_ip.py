"""The rate limiters key on whatever this returns, so getting it wrong is
not cosmetic: one shared value meters the whole site in a single bucket,
and a client-controlled value hands every request a fresh one.
"""

from __future__ import annotations

import pytest

from app.core import client_ip as module
from app.core.client_ip import client_ip


class FakeClient:
    def __init__(self, host: str | None):
        self.host = host


class FakeRequest:
    def __init__(self, host: str | None = "10.0.0.1", headers: dict | None = None):
        self.client = FakeClient(host) if host else None
        self.headers = headers or {}


@pytest.fixture
def trusting(monkeypatch):
    monkeypatch.setattr(module.settings, "trust_proxy_headers", True)


@pytest.fixture
def untrusting(monkeypatch):
    monkeypatch.setattr(module.settings, "trust_proxy_headers", False)


class TestWithoutATrustedProxy:
    def test_the_forwarded_header_is_ignored(self, untrusting):
        """Anyone can send this header. Honouring it on a directly reachable
        server lets a single client rotate through fabricated addresses and
        never hit the limit."""
        request = FakeRequest(host="10.0.0.1", headers={"x-forwarded-for": "1.2.3.4"})
        assert client_ip(request) == "10.0.0.1"

    def test_the_socket_address_is_used(self, untrusting):
        assert client_ip(FakeRequest(host="203.0.113.9")) == "203.0.113.9"


class TestBehindATrustedProxy:
    def test_the_forwarded_address_wins_over_the_proxy_socket(self, trusting):
        """This is the whole point: without it every visitor arrives as the
        proxy's address and shares one rate-limit bucket."""
        request = FakeRequest(
            host="172.19.0.5",  # Caddy's container address
            headers={"x-forwarded-for": "203.0.113.9"},
        )
        assert client_ip(request) == "203.0.113.9"

    def test_the_rightmost_hop_is_taken_not_the_leftmost(self, trusting):
        """A proxy appends the address it saw, so a value the client invented
        sits to the left of the hop we actually trust. Reading the leftmost
        entry is the classic spoofable mistake."""
        request = FakeRequest(
            host="172.19.0.5",
            headers={"x-forwarded-for": "1.2.3.4, 203.0.113.9"},
        )
        assert client_ip(request) == "203.0.113.9"

    def test_whitespace_and_empty_entries_do_not_produce_a_blank_key(self, trusting):
        request = FakeRequest(
            host="172.19.0.5",
            headers={"x-forwarded-for": " 1.2.3.4 ,  203.0.113.9 , "},
        )
        assert client_ip(request) == "203.0.113.9"

    def test_a_missing_header_falls_back_to_the_socket(self, trusting):
        assert client_ip(FakeRequest(host="172.19.0.5")) == "172.19.0.5"

    def test_a_header_of_only_separators_falls_back_rather_than_returning_empty(self, trusting):
        request = FakeRequest(host="172.19.0.5", headers={"x-forwarded-for": " , , "})
        assert client_ip(request) == "172.19.0.5"


def test_no_client_at_all_returns_none(untrusting):
    """ASGI permits request.client to be absent. Returning None lets the
    caller skip rate limiting rather than keying everything under 'None'."""
    assert client_ip(FakeRequest(host=None)) is None
