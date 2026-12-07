"""Utility helpers, authentication decorators, and input validators."""

import re
from functools import wraps
from urllib.parse import urljoin, urlparse

from flask import flash, g, redirect, request, session, url_for

USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]{3,30}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

AVATAR_PALETTE = [
    "#6366f1",  # Indigo
    "#3b82f6",  # Electric Blue
    "#8b5cf6",  # Violet
    "#06b6d4",  # Cyan
    "#f59e0b",  # Amber
    "#10b981",  # Emerald
]


def pick_avatar_color(username: str) -> str:
    """Choose a deterministic accent color from the username."""
    if not username:
        return AVATAR_PALETTE[0]
    index = sum(ord(ch) for ch in username.lower()) % len(AVATAR_PALETTE)
    return AVATAR_PALETTE[index]


def is_safe_redirect_url(target: str | None) -> bool:
    """Ensure post-login redirects stay on the same origin."""
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def login_required(view_func):
    """Protect routes so only authenticated students may access them."""

    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if g.current_user is None:
            flash("Please log in to access your StudyPilot workspace.", "warning")
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        return view_func(*args, **kwargs)

    return wrapped_view


def validate_registration_input(
    full_name: str,
    username: str,
    email: str,
    password: str,
    confirm_password: str,
) -> list[str]:
    """Validate registration form fields and return a list of error messages."""
    errors: list[str] = []

    if not full_name or len(full_name) < 2 or len(full_name) > 120:
        errors.append("Full name must be between 2 and 120 characters.")

    if not USERNAME_PATTERN.match(username):
        errors.append(
            "Username must be 3 to 30 characters and contain only letters, numbers, or underscores."
        )

    if not EMAIL_PATTERN.match(email) or len(email) > 120:
        errors.append("Please enter a valid email address.")

    if len(password) < 8:
        errors.append("Password must be at least 8 characters long.")
    elif password != confirm_password:
        errors.append("Passwords do not match.")

    return errors


def login_user_session(user_id: int) -> None:
    """Store authenticated user id in session cleanly."""
    session.clear()
    session["user_id"] = user_id
    session.permanent = True


def logout_user_session() -> None:
    """Clear current user session."""
    session.clear()
