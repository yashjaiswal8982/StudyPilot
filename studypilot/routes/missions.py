"""Mission management blueprint: CRUD, filtering, sorting, and completion."""

from datetime import datetime

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from studypilot.extensions import db
from studypilot.models import Mission
from studypilot.services.gamification import (
    DIFFICULTY_XP,
    MISSION_CATEGORIES,
    complete_mission_workflow,
    get_mission_xp,
)
from studypilot.utils import login_required

missions_bp = Blueprint("missions", __name__, url_prefix="/missions")


def _parse_deadline(raw_value: str) -> datetime | None:
    """Parse HTML datetime-local or YYYY-MM-DD string into naive UTC datetime."""
    cleaned = raw_value.strip()
    if not cleaned:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(cleaned, fmt)
            if fmt == "%Y-%m-%d":
                parsed = parsed.replace(hour=23, minute=59)
            return parsed
        except ValueError:
            continue
    raise ValueError("Invalid deadline format.")


def _get_owned_mission_or_abort(mission_id: int) -> Mission:
    """Fetch a mission by ID and verify the logged-in user owns it."""
    mission = db.session.get(Mission, mission_id)
    if mission is None:
        abort(404)
    if mission.user_id != g.current_user.id:
        abort(403)
    return mission


@missions_bp.route("/")
@login_required
def index():
    """List missions with filtering by difficulty/status and sorting by deadline."""
    status_filter = request.args.get("status", "all").strip().lower()
    difficulty_filter = request.args.get("difficulty", "all").strip()
    sort_by = request.args.get("sort", "deadline_asc").strip()

    query = Mission.query.filter_by(user_id=g.current_user.id)

    if status_filter in ("pending", "completed"):
        query = query.filter(Mission.status == status_filter)

    if difficulty_filter in DIFFICULTY_XP:
        query = query.filter(Mission.difficulty == difficulty_filter)

    if sort_by == "deadline_desc":
        query = query.order_by(Mission.deadline.is_(None), Mission.deadline.desc(), Mission.created_at.desc())
    elif sort_by == "newest":
        query = query.order_by(Mission.created_at.desc())
    else:
        sort_by = "deadline_asc"
        query = query.order_by(Mission.deadline.is_(None), Mission.deadline.asc(), Mission.created_at.desc())

    missions = query.all()
    pending_count = Mission.query.filter_by(user_id=g.current_user.id, status="pending").count()
    completed_count = Mission.query.filter_by(user_id=g.current_user.id, status="completed").count()

    return render_template(
        "missions/index.html",
        missions=missions,
        categories=MISSION_CATEGORIES,
        difficulty_xp=DIFFICULTY_XP,
        status_filter=status_filter,
        difficulty_filter=difficulty_filter,
        sort_by=sort_by,
        pending_count=pending_count,
        completed_count=completed_count,
    )


@missions_bp.route("/create", methods=["POST"])
@login_required
def create():
    """Create a new academic mission with backend-determined XP reward."""
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    category = request.form.get("category", "Study").strip()
    difficulty = request.form.get("difficulty", "Easy").strip()
    deadline_raw = request.form.get("deadline", "")
    next_target = request.form.get("next", "")

    errors: list[str] = []
    if not title or len(title) > 150:
        errors.append("Mission title is required and must be 150 characters or fewer.")
    if category not in MISSION_CATEGORIES:
        errors.append("Please choose a valid mission category.")
    if difficulty not in DIFFICULTY_XP:
        errors.append("Please choose a valid mission difficulty.")

    deadline = None
    try:
        deadline = _parse_deadline(deadline_raw)
    except ValueError:
        errors.append("Please provide a valid deadline date and time.")

    if errors:
        for err in errors:
            flash(err, "danger")
        if next_target == "dashboard":
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("missions.index"))

    mission = Mission(
        user_id=g.current_user.id,
        title=title,
        description=description,
        category=category,
        difficulty=difficulty,
        xp_reward=get_mission_xp(difficulty),
        deadline=deadline,
        status="pending",
    )
    db.session.add(mission)
    db.session.commit()

    flash(f"Mission '{mission.title}' created (+{mission.xp_reward} XP reward).", "success")
    if next_target == "dashboard":
        return redirect(url_for("dashboard.index"))
    return redirect(url_for("missions.index"))


@missions_bp.route("/<int:mission_id>")
@login_required
def detail(mission_id: int):
    """View details for a single mission owned by the current student."""
    mission = _get_owned_mission_or_abort(mission_id)
    return render_template(
        "missions/detail.html",
        mission=mission,
        categories=MISSION_CATEGORIES,
        difficulty_xp=DIFFICULTY_XP,
    )


@missions_bp.route("/<int:mission_id>/edit", methods=["POST"])
@login_required
def edit(mission_id: int):
    """Update an owned mission's fields."""
    mission = _get_owned_mission_or_abort(mission_id)

    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    category = request.form.get("category", mission.category).strip()
    difficulty = request.form.get("difficulty", mission.difficulty).strip()
    deadline_raw = request.form.get("deadline", "")

    errors: list[str] = []
    if not title or len(title) > 150:
        errors.append("Mission title is required and must be 150 characters or fewer.")
    if category not in MISSION_CATEGORIES:
        errors.append("Invalid mission category.")
    if difficulty not in DIFFICULTY_XP:
        errors.append("Invalid mission difficulty.")

    deadline = mission.deadline
    try:
        deadline = _parse_deadline(deadline_raw)
    except ValueError:
        errors.append("Invalid deadline format.")

    if errors:
        for err in errors:
            flash(err, "danger")
        return redirect(url_for("missions.detail", mission_id=mission.id))

    mission.title = title
    mission.description = description
    mission.category = category
    mission.deadline = deadline

    # Only allow difficulty/reward adjustments before completion
    if mission.status != "completed":
        mission.difficulty = difficulty
        mission.xp_reward = get_mission_xp(difficulty)

    db.session.commit()
    flash("Mission updated successfully.", "success")
    return redirect(url_for("missions.detail", mission_id=mission.id))


@missions_bp.route("/<int:mission_id>/complete", methods=["POST"])
@login_required
def complete(mission_id: int):
    """Complete a mission and trigger XP, level, streak, and achievement updates."""
    mission = _get_owned_mission_or_abort(mission_id)
    next_target = request.form.get("next", "")

    result = complete_mission_workflow(g.current_user, mission)
    if result["already_completed"]:
        flash("This mission has already been completed.", "info")
    else:
        msg = f"Mission completed! Earned +{result['xp_gained']} XP."
        if result["bonuses"]:
            msg += " (" + ", ".join(result["bonuses"]) + ")"
        flash(msg, "success")

        if result["new_level"]:
            flash(
                f"🎉 Level Up! You reached Level {result['new_level']}!",
                "success",
            )

        for badge in result["unlocked_achievements"]:
            flash(f"🏆 Achievement Unlocked: {badge.name}!", "warning")

    if next_target == "dashboard":
        return redirect(url_for("dashboard.index"))
    if next_target == "detail":
        return redirect(url_for("missions.detail", mission_id=mission.id))
    return redirect(url_for("missions.index"))


@missions_bp.route("/<int:mission_id>/delete", methods=["POST"])
@login_required
def delete(mission_id: int):
    """Delete an owned mission without altering previously earned XP."""
    mission = _get_owned_mission_or_abort(mission_id)
    title = mission.title
    db.session.delete(mission)
    db.session.commit()
    flash(f"Mission '{title}' deleted.", "info")
    return redirect(url_for("missions.index"))
