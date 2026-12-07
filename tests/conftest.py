"""Shared pytest fixtures for StudyPilot tests."""

import re

import pytest

from studypilot import create_app
from studypilot.extensions import db


@pytest.fixture()
def app():
    """Create an isolated Flask app backed by an in-memory SQLite database."""
    test_app = create_app("testing")
    with test_app.app_context():
        db.create_all()
    yield test_app
    with test_app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """Provide a Flask test client."""
    return app.test_client()


def extract_csrf(response) -> str:
    """Extract CSRF token from a rendered HTML page."""
    html = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    if not match:
        match = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]+)"', html)
    assert match is not None, "CSRF token not found in HTML response"
    return match.group(1)


def register_user(
    client,
    *,
    full_name: str = "Alex Rivera",
    username: str = "alex_rivera",
    email: str = "alex@example.edu",
    password: str = "StrongPass123!",
    confirm_password: str | None = None,
):
    """Helper to register a user through the real /register endpoint."""
    page = client.get("/register")
    token = extract_csrf(page)
    return client.post(
        "/register",
        data={
            "csrf_token": token,
            "full_name": full_name,
            "username": username,
            "email": email,
            "password": password,
            "confirm_password": confirm_password if confirm_password is not None else password,
        },
        follow_redirects=False,
    )


def login_user(client, *, identifier: str, password: str):
    """Helper to log in through the real /login endpoint."""
    page = client.get("/login")
    token = extract_csrf(page)
    return client.post(
        "/login",
        data={
            "csrf_token": token,
            "identifier": identifier,
            "password": password,
        },
        follow_redirects=False,
    )
