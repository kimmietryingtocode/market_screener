"""The shared demo account: a reviewer can look around without signing up.

The risk being guarded here is that a convenience path becomes a hole —
an endpoint that exists where it shouldn't, that skips the rate limiter,
or that ships a working password to every browser that loads the page.
"""

from __future__ import annotations

import uuid

import jwt
import pytest

from app.core.config import settings
from app.services import auth_service
from app.services.conftest import requires_db
from app.services.errors import NotFoundError, UnauthorizedError


@pytest.fixture
def unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "demo_email", None)
    monkeypatch.setattr(settings, "demo_password", None)


class TestWhenNoDemoIsConfigured:
    def test_it_raises_not_found_rather_than_failing_later(self, unconfigured):
        """404, so an environment that should not offer a demo does not
        advertise one. It must also not reach the database: the check
        happens before any connection is used, which is why None is a safe
        argument here."""
        with pytest.raises(NotFoundError):
            auth_service.demo_login(None)

    def test_a_half_configured_demo_is_still_refused(self, monkeypatch):
        """An email with no password would otherwise fall through to
        login() and be compared against the stored hash."""
        monkeypatch.setattr(settings, "demo_email", "demo@example.com")
        monkeypatch.setattr(settings, "demo_password", None)
        with pytest.raises(NotFoundError):
            auth_service.demo_login(None)


@requires_db
class TestWhenADemoIsConfigured:
    def test_it_returns_a_token_for_that_account_and_its_email(self, connection, monkeypatch):
        email = f"demo-{uuid.uuid4().hex}@example.com"
        password = "a-demo-password-nobody-types"
        auth_service.register(connection, email, password)
        monkeypatch.setattr(settings, "demo_email", email)
        monkeypatch.setattr(settings, "demo_password", password)
        try:
            token, returned_email = auth_service.demo_login(connection)

            payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
            assert isinstance(payload["user_id"], int)
            assert returned_email == email.lower()
        finally:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM users WHERE email = %s", (email.lower(),))

    def test_the_email_is_normalised_the_way_login_expects(self, connection, monkeypatch):
        """Configured with different casing than stored — login() lowercases,
        so this must work rather than 401."""
        email = f"Demo-{uuid.uuid4().hex}@Example.COM"
        password = "a-demo-password-nobody-types"
        auth_service.register(connection, email, password)
        monkeypatch.setattr(settings, "demo_email", email.upper())
        monkeypatch.setattr(settings, "demo_password", password)
        try:
            token, returned_email = auth_service.demo_login(connection)
            assert token
            assert returned_email == email.lower()
        finally:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM users WHERE email = %s", (email.lower(),))

    def test_a_wrong_configured_password_is_unauthorized_not_a_free_pass(self, connection, monkeypatch):
        """The demo must not bypass password verification. If it did, the
        endpoint would mint a token for the account whatever was configured."""
        email = f"demo-{uuid.uuid4().hex}@example.com"
        auth_service.register(connection, email, "the-real-password")
        monkeypatch.setattr(settings, "demo_email", email)
        monkeypatch.setattr(settings, "demo_password", "not-the-real-password")
        try:
            with pytest.raises(UnauthorizedError):
                auth_service.demo_login(connection)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM users WHERE email = %s", (email.lower(),))

    def test_it_is_metered_by_the_same_rate_limiter_as_a_normal_login(self, connection, monkeypatch):
        """Going through login() is deliberate. An unmetered demo endpoint
        would be an unauthenticated way to make the API do work."""
        email = f"demo-{uuid.uuid4().hex}@example.com"
        password = "a-demo-password-nobody-types"
        auth_service.register(connection, email, password)
        monkeypatch.setattr(settings, "demo_email", email)
        monkeypatch.setattr(settings, "demo_password", password)

        seen = []
        monkeypatch.setattr(
            auth_service.rate_limit, "check_login", lambda ip: seen.append(ip) or False
        )
        try:
            with pytest.raises(Exception) as caught:
                auth_service.demo_login(connection, client_ip="203.0.113.9")
            assert "too many login attempts" in str(caught.value)
            assert seen == ["203.0.113.9"]
        finally:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM users WHERE email = %s", (email.lower(),))
