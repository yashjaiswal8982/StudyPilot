"""Student profile and account settings blueprint."""

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func

from studypilot.extensions import db
from studypilot.models import User, UserAchievement
from studypilot.services.gamification import (
    effective_current_streak,
    ensure_user_stats,
    get_level_progress_summary,
)
from studypilot.utils import AVATAR_PALETTE, EMAIL_PATTERN, USERNAME_PATTERN, login_required

profile_bp = Blueprint("profile", __name__)


@profile_bp.route("/profile")
@login_required
def index():
    """Display the authenticated student's full profile."""
    user = g.current_user
    progress, streak = ensure_user_stats(user)
    level_info = get_level_progress_summary(progress.total_xp)
    live_streak = effective_current_streak(streak)

    badges = (
        UserAchievement.query.filter_by(user_id=user.id)
        .order_by(UserAchievement.unlocked_at.desc())
        .all()
    )

    return render_template(
        "profile.html",
        user=user,
        progress=progress,
        streak=streak,
        live_streak=live_streak,
        level_info=level_info,
        badges=badges,
    )


@profile_bp.route("/settings")
@login_required
def settings():
    """Display settings page for profile updates, password change, and account info."""
    return render_template(
        "settings.html",
        user=g.current_user,
        avatar_palette=AVATAR_PALETTE,
    )


@profile_bp.route("/settings/profile", methods=["POST"])
@login_required
def update_profile():
    """Update the logged-in student's profile details."""
    user = g.current_user
    full_name = request.form.get("full_name", "").strip()
    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()
    bio = request.form.get("bio", "").strip()
    avatar_color = request.form.get("avatar_color", user.avatar_color).strip()

    errors: list[str] = []
    if not full_name or len(full_name) < 2 or len(full_name) > 120:
        errors.append("Full name must be between 2 and 120 characters.")
    if not USERNAME_PATTERN.match(username):
        errors.append("Username must be 3-30 characters (letters, numbers, underscores).")
    if not EMAIL_PATTERN.match(email) or len(email) > 120:
        errors.append("Please enter a valid email address.")
    if len(bio) > 255:
        errors.append("Bio must be 255 characters or fewer.")
    if avatar_color not in AVATAR_PALETTE:
        avatar_color = user.avatar_color

    if not errors:
        dup_user = User.query.filter(
            func.lower(User.username) == username.lower(),
            User.id != user.id,
        ).first()
        if dup_user is not None:
            errors.append("That username is already in use.")

        dup_email = User.query.filter(
            func.lower(User.email) == email.lower(),
            User.id != user.id,
        ).first()
        if dup_email is not None:
            errors.append("That email address is already registered.")

    if errors:
        for err in errors:
            flash(err, "danger")
        return redirect(url_for("profile.settings"))

    user.full_name = full_name
    user.username = username
    user.email = email
    user.bio = bio
    user.avatar_color = avatar_color
    db.session.commit()

    flash("Profile updated successfully.", "success")
    return redirect(url_for("profile.settings"))


@profile_bp.route("/settings/password", methods=["POST"])
@login_required
def change_password():
    """Update the logged-in student's password after verifying the current password."""
    user = g.current_user
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not user.check_password(current_password):
        flash("Current password is incorrect.", "danger")
        return redirect(url_for("profile.settings"))

    if len(new_password) < 8:
        flash("New password must be at least 8 characters long.", "danger")
        return redirect(url_for("profile.settings"))

    if new_password != confirm_password:
        flash("New passwords do not match.", "danger")
        return redirect(url_for("profile.settings"))

    user.set_password(new_password)
    db.session.commit()
    flash("Your password has been updated.", "success")
    return redirect(url_for("profile.settings"))
