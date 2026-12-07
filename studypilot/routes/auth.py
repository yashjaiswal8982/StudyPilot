"""Authentication blueprint: registration, login, and logout."""

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func

from studypilot.extensions import db
from studypilot.models import Streak, User, UserProgress
from studypilot.utils import (
    is_safe_redirect_url,
    login_required,
    login_user_session,
    logout_user_session,
    pick_avatar_color,
    validate_registration_input,
)

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new student account with initial progress and streak records."""
    if g.current_user is not None:
        return redirect(url_for("dashboard.index"))

    form_data = {"full_name": "", "username": "", "email": ""}

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        form_data = {
            "full_name": full_name,
            "username": username,
            "email": email,
        }

        errors = validate_registration_input(
            full_name=full_name,
            username=username,
            email=email,
            password=password,
            confirm_password=confirm_password,
        )

        # Case-insensitive duplicate check for username and email
        if not errors:
            existing_username = User.query.filter(
                func.lower(User.username) == username.lower()
            ).first()
            if existing_username is not None:
                errors.append("That username is already taken. Please choose another.")

            existing_email = User.query.filter(
                func.lower(User.email) == email.lower()
            ).first()
            if existing_email is not None:
                errors.append("An account with that email address already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("auth/register.html", form_data=form_data), 400

        user = User(
            full_name=full_name,
            username=username,
            email=email,
            avatar_color=pick_avatar_color(username),
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        # Initialize progress and streak records for the new student
        db.session.add(UserProgress(user_id=user.id, total_xp=0, current_level=1))
        db.session.add(Streak(user_id=user.id, current_streak=0, longest_streak=0))
        db.session.commit()

        login_user_session(user.id)
        flash(
            f"Welcome to StudyPilot, {user.full_name}! Your Grindly journey starts now.",
            "success",
        )
        return redirect(url_for("dashboard.index"))

    return render_template("auth/register.html", form_data=form_data)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate a student using email or username and password."""
    if g.current_user is not None:
        return redirect(url_for("dashboard.index"))

    identifier = ""
    next_url = request.args.get("next") or request.form.get("next") or ""

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")

        if not identifier or not password:
            flash("Please enter both your email/username and password.", "danger")
            return render_template(
                "auth/login.html", identifier=identifier, next_url=next_url
            ), 400

        lowered = identifier.lower()
        user = User.query.filter(
            (func.lower(User.email) == lowered) | (func.lower(User.username) == lowered)
        ).first()

        if user is None or not user.check_password(password):
            flash("Invalid email/username or password.", "danger")
            return render_template(
                "auth/login.html", identifier=identifier, next_url=next_url
            ), 401

        login_user_session(user.id)
        flash(f"Welcome back, {user.full_name}. Let's grind today!", "success")

        if is_safe_redirect_url(next_url):
            return redirect(next_url)
        return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html", identifier=identifier, next_url=next_url)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Log out the currently authenticated student."""
    logout_user_session()
    flash("You have been logged out. See you on your next grind!", "info")
    return redirect(url_for("main.landing"))
