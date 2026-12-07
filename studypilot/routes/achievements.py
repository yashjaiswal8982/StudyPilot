"""Achievements and badges blueprint."""

from flask import Blueprint, g, render_template

from studypilot.models import Achievement, UserAchievement
from studypilot.utils import login_required

achievements_bp = Blueprint("achievements", __name__, url_prefix="/achievements")


@achievements_bp.route("/")
@login_required
def index():
    """Display all achievements with locked/unlocked status and unlock dates."""
    catalog = Achievement.query.order_by(Achievement.sort_order.asc()).all()
    unlocked_rows = UserAchievement.query.filter_by(user_id=g.current_user.id).all()
    unlocked_map = {row.achievement_id: row.unlocked_at for row in unlocked_rows}

    items = [
        {
            "achievement": ach,
            "unlocked": ach.id in unlocked_map,
            "unlocked_at": unlocked_map.get(ach.id),
        }
        for ach in catalog
    ]

    return render_template(
        "achievements.html",
        items=items,
        unlocked_count=len(unlocked_map),
        total_count=len(catalog),
    )
