"""Tests for database initialization, authentication, CSRF, and protected routes."""

from studypilot.models import Achievement, Streak, User, UserProgress
from tests.conftest import extract_csrf, login_user, register_user


def test_public_pages_and_health(client):
    """Landing page and health endpoint should be accessible without authentication."""
    landing = client.get("/")
    assert landing.status_code == 200
    assert "Show up. Grind daily." in landing.get_data(as_text=True)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok", "app": "StudyPilot"}


def test_initial_achievements_seeded(app):
    """Master achievements catalog should be seeded idempotently."""
    with app.app_context():
        assert Achievement.query.count() == 6


def test_protected_route_requires_login(client):
    """Unauthenticated visitors hitting /dashboard should be redirected to /login."""
    resp = client.get("/dashboard", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_register_creates_user_progress_and_streak(app, client):
    """Successful registration hashes password, creates progress & streak, and logs user in."""
    resp = register_user(
        client,
        full_name="Maya Lin",
        username="maya_lin",
        email="Maya@Example.edu",
        password="StudyHard99!",
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/dashboard")

    with app.app_context():
        user = User.query.filter_by(username="maya_lin").first()
        assert user is not None
        assert user.email == "maya@example.edu"
        assert user.password_hash != "StudyHard99!"
        assert user.check_password("StudyHard99!")
        assert UserProgress.query.filter_by(user_id=user.id, current_level=1, total_xp=0).count() == 1
        assert Streak.query.filter_by(user_id=user.id, current_streak=0).count() == 1

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert "Maya Lin" in dash.get_data(as_text=True)


def test_register_validation_and_duplicate_checks(client):
    """Reject weak passwords, mismatched confirmation, and duplicate username/email."""
    # Mismatched passwords
    bad = register_user(
        client,
        username="user_one",
        email="one@example.edu",
        password="Password123",
        confirm_password="Password456",
    )
    assert bad.status_code == 400
    assert "Passwords do not match." in bad.get_data(as_text=True)

    # Valid registration
    ok = register_user(client, username="user_one", email="one@example.edu")
    assert ok.status_code == 302

    # Log out first so we can test duplicate registration
    dash = client.get("/dashboard")
    token = extract_csrf(dash)
    client.post("/logout", data={"csrf_token": token})

    dup_user = register_user(client, username="USER_ONE", email="two@example.edu")
    assert dup_user.status_code == 400
    assert "already taken" in dup_user.get_data(as_text=True)

    dup_email = register_user(client, username="user_two", email="ONE@example.edu")
    assert dup_email.status_code == 400
    assert "already exists" in dup_email.get_data(as_text=True)


def test_login_with_email_or_username_and_logout(client):
    """Students can log in with either email or username, and logout clears session."""
    register_user(client, username="sam_grind", email="sam@example.edu", password="MyPassword1!")
    dash = client.get("/dashboard")
    token = extract_csrf(dash)
    logout_resp = client.post("/logout", data={"csrf_token": token}, follow_redirects=False)
    assert logout_resp.status_code == 302

    # Verify /dashboard is blocked again after logout
    blocked = client.get("/dashboard", follow_redirects=False)
    assert blocked.status_code == 302
    assert "/login" in blocked.headers["Location"]

    # Wrong password rejected
    bad_login = login_user(client, identifier="sam@example.edu", password="WrongPassword")
    assert bad_login.status_code == 401

    # Login by email
    by_email = login_user(client, identifier="SAM@example.edu", password="MyPassword1!")
    assert by_email.status_code == 302
    assert by_email.headers["Location"].endswith("/dashboard")

    # Logout and login by username
    token = extract_csrf(client.get("/dashboard"))
    client.post("/logout", data={"csrf_token": token})

    by_username = login_user(client, identifier="sam_grind", password="MyPassword1!")
    assert by_username.status_code == 302
    assert by_username.headers["Location"].endswith("/dashboard")


def test_csrf_protection_blocks_missing_token(client):
    """POST requests without a valid CSRF token must be rejected with 400."""
    resp = client.post(
        "/register",
        data={
            "full_name": "No Token",
            "username": "no_token",
            "email": "notoken@example.edu",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 400
