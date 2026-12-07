"""Authenticated student dashboard blueprint."""

from datetime import datetime, timedelta

from flask import Blueprint, g, render_template
from sqlalchemy import or_

from studypilot.models import Mission, UserAchievement, XPTransaction, utc_now
from studypilot.services.gamification import (
    DIFFICULTY_XP,
    MISSION_CATEGORIES,
    MOTIVATIONAL_MESSAGES,
    effective_current_streak,
    ensure_user_stats,
    get_level_progress_summary,
)
from studypilot.services.social import current_week_start, get_weekly_leaderboard
from studypilot.utils import login_required

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def index():
    """Render the student dashboard backed strictly by real database records."""
    user = g.current_user
    progress, streak = ensure_user_stats(user)

    now = utc_now()
    today = now.date()
    day_start = datetime(today.year, today.month, today.day)
    day_end = day_start + timedelta(days=1)
    week_start = current_week_start()

    level_info = get_level_progress_summary(progress.total_xp)
    live_streak = effective_current_streak(streak, today=today)

    # Today's missions: due today, pending without deadline, or completed today
    todays_missions = (
        Mission.query.filter(
            Mission.user_id == user.id,
            or_(
                (Mission.deadline >= day_start) & (Mission.deadline < day_end),
                (Mission.status == "pending") & (Mission.deadline.is_(None)),
                (Mission.completed_at >= day_start) & (Mission.completed_at < day_end),
            ),
        )
        .order_by(
            Mission.status.asc(),
            Mission.deadline.is_(None),
            Mission.deadline.asc(),
            Mission.created_at.desc(),
        )
        .limit(8)
        .all()
    )

    pending_total = Mission.query.filter_by(user_id=user.id, status="pending").count()
    completed_total = Mission.query.filter_by(user_id=user.id, status="completed").count()
    weekly_completed_count = Mission.query.filter(
        Mission.user_id == user.id,
        Mission.status == "completed",
        Mission.completed_at >= week_start,
    ).count()

    recent_transactions = (
        XPTransaction.query.filter_by(user_id=user.id)
        .order_by(XPTransaction.created_at.desc())
        .limit(6)
        .all()
    )

    recent_badges = (
        UserAchievement.query.filter_by(user_id=user.id)
        .order_by(UserAchievement.unlocked_at.desc())
        .limit(4)
        .all()
    )

    leaderboard_preview = get_weekly_leaderboard(limit=5)
    motivation = MOTIVATIONAL_MESSAGES[today.toordinal() % len(MOTIVATIONAL_MESSAGES)]

    return render_template(
        "dashboard.html",
        user=user,
        today_display=today.strftime("%A, %B %d, %Y"),
        motivation=motivation,
        progress=progress,
        streak=streak,
        live_streak=live_streak,
        level_info=level_info,
        todays_missions=todays_missions,
        pending_total=pending_total,
        completed_total=completed_total,
        weekly_completed_count=weekly_completed_count,
        recent_transactions=recent_transactions,
        recent_badges=recent_badges,
        leaderboard_preview=leaderboard_preview,
        categories=MISSION_CATEGORIES,
        difficulty_xp=DIFFICULTY_XP,
    )
