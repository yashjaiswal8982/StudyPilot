"""Gamification engine: XP awards, level thresholds, daily streaks, and achievements."""

from datetime import date, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from studypilot.extensions import db
from studypilot.models import (
    Achievement,
    Mission,
    Streak,
    User,
    UserAchievement,
    UserProgress,
    XPTransaction,
    utc_now,
)

MISSION_CATEGORIES = [
    "Study",
    "Assignment",
    "Exam Preparation",
    "Project",
    "Personal",
]

DIFFICULTY_XP = {
    "Easy": 10,
    "Medium": 25,
    "Hard": 50,
}

DAILY_ALL_MISSIONS_BONUS_XP = 20
STREAK_7_DAY_BONUS_XP = 50
CHALLENGE_WIN_BONUS_XP = 30

MOTIVATIONAL_MESSAGES = [
    "Show up today. Small daily wins compound into unstoppable momentum.",
    "Discipline beats motivation when it counts. Knock out one mission right now.",
    "Every completed mission is proof of who you are becoming.",
    "Protect the streak. Focus on execution over excuses.",
    "The Grindly Mindset: consistency first, intensity second.",
]


def xp_required_for_level(level: int) -> int:
    """Return total cumulative XP required to reach a given level.

    Level 1: 0, Level 2: 100, Level 3: 250, Level 4: 450,
    Level 5: 700, Level 6: 1000, Level 7: 1350, ...
    """
    if level <= 1:
        return 0
    return 25 * (level - 1) * (level + 2)


def calculate_level_for_xp(total_xp: int) -> int:
    """Determine the student's level from total XP."""
    xp = max(0, int(total_xp))
    level = 1
    while xp >= xp_required_for_level(level + 1):
        level += 1
    return level


def get_level_progress_summary(total_xp: int) -> dict:
    """Compute level progression details for UI progress bars."""
    current_level = calculate_level_for_xp(total_xp)
    current_floor = xp_required_for_level(current_level)
    next_threshold = xp_required_for_level(current_level + 1)
    span = max(1, next_threshold - current_floor)
    gained_in_level = max(0, total_xp - current_floor)
    percent = min(100, round((gained_in_level / span) * 100))
    return {
        "current_level": current_level,
        "total_xp": total_xp,
        "current_floor": current_floor,
        "next_threshold": next_threshold,
        "xp_to_next_level": max(0, next_threshold - total_xp),
        "percent": percent,
    }


def get_mission_xp(difficulty: str) -> int:
    """Backend-controlled XP lookup by difficulty."""
    return DIFFICULTY_XP.get(difficulty, DIFFICULTY_XP["Easy"])


def ensure_user_stats(user: User) -> tuple[UserProgress, Streak]:
    """Ensure UserProgress and Streak rows exist for a user."""
    progress = user.progress
    if progress is None:
        progress = UserProgress(user_id=user.id, total_xp=0, current_level=1)
        db.session.add(progress)

    streak = user.streak
    if streak is None:
        streak = Streak(user_id=user.id, current_streak=0, longest_streak=0)
        db.session.add(streak)

    db.session.flush()
    return progress, streak


def award_xp(
    user: User,
    amount: int,
    source_type: str,
    description: str,
    reference_key: str,
    source_id: int | None = None,
) -> tuple[bool, int | None]:
    """Record an immutable XP transaction idempotently and update user level.

    Returns (awarded: bool, new_level_if_leveled_up: int | None).
    """
    if amount <= 0:
        return False, None

    existing = XPTransaction.query.filter_by(
        user_id=user.id, reference_key=reference_key
    ).first()
    if existing is not None:
        return False, None

    progress, _ = ensure_user_stats(user)

    tx = XPTransaction(
        user_id=user.id,
        amount=amount,
        source_type=source_type,
        source_id=source_id,
        reference_key=reference_key,
        description=description,
    )
    try:
        with db.session.begin_nested():
            db.session.add(tx)
            db.session.flush()
    except IntegrityError:
        return False, None

    old_level = progress.current_level
    progress.total_xp += amount
    new_level = calculate_level_for_xp(progress.total_xp)
    progress.current_level = new_level

    leveled_up = new_level if new_level > old_level else None
    return True, leveled_up


def effective_current_streak(streak: Streak | None, today: date | None = None) -> int:
    """Return the live streak count, accounting for missed full calendar days."""
    if streak is None or streak.last_activity_date is None:
        return 0
    if today is None:
        today = utc_now().date()
    gap = (today - streak.last_activity_date).days
    if gap <= 1:
        return streak.current_streak
    return 0


def update_streak_for_completion(user: User, activity_date: date) -> tuple[int, bool]:
    """Update daily streak on a qualifying mission completion.

    Returns (current_streak, hit_seven_day_milestone_now).
    """
    _, streak = ensure_user_stats(user)
    last_date = streak.last_activity_date

    if last_date == activity_date:
        return streak.current_streak, False

    if last_date == activity_date - timedelta(days=1):
        streak.current_streak += 1
    else:
        streak.current_streak = 1

    streak.last_activity_date = activity_date
    if streak.current_streak > streak.longest_streak:
        streak.longest_streak = streak.current_streak

    hit_seven = streak.current_streak == 7
    return streak.current_streak, hit_seven


def _is_eligible_daily_bonus(user_id: int, today: date) -> bool:
    """Return True if all eligible missions for today are completed."""
    day_start = datetime(today.year, today.month, today.day)
    day_end = day_start + timedelta(days=1)

    due_today = Mission.query.filter(
        Mission.user_id == user_id,
        Mission.deadline >= day_start,
        Mission.deadline < day_end,
    ).all()

    eligible = due_today
    if not eligible:
        eligible = Mission.query.filter(
            Mission.user_id == user_id,
            Mission.deadline.is_(None),
            Mission.created_at >= day_start,
            Mission.created_at < day_end,
        ).all()

    if not eligible:
        return False

    return all(m.status == "completed" for m in eligible)


def evaluate_and_unlock_achievements(
    user: User, completed_mission: Mission | None = None
) -> list[Achievement]:
    """Check all achievement conditions and unlock any newly qualified badges."""
    progress, streak = ensure_user_stats(user)

    unlocked_ids = {
        row[0]
        for row in db.session.query(UserAchievement.achievement_id)
        .filter_by(user_id=user.id)
        .all()
    }
    catalog = Achievement.query.order_by(Achievement.sort_order.asc()).all()
    newly_unlocked: list[Achievement] = []

    early_bird_qualified = (
        completed_mission is not None
        and completed_mission.deadline is not None
        and completed_mission.completed_at is not None
        and completed_mission.completed_at <= completed_mission.deadline
    )
    if not early_bird_qualified:
        early_bird_qualified = (
            Mission.query.filter(
                Mission.user_id == user.id,
                Mission.status == "completed",
                Mission.deadline.isnot(None),
                Mission.completed_at.isnot(None),
                Mission.completed_at <= Mission.deadline,
            ).first()
            is not None
        )

    conditions = {
        "first_mission": progress.completed_missions_count >= 1,
        "consistency_starter": max(streak.current_streak, streak.longest_streak) >= 3,
        "weekly_warrior": max(streak.current_streak, streak.longest_streak) >= 7,
        "xp_collector": progress.total_xp >= 1000,
        "mission_master": progress.completed_missions_count >= 50,
        "early_bird": early_bird_qualified,
    }

    for achievement in catalog:
        if achievement.id in unlocked_ids:
            continue
        if conditions.get(achievement.code, False):
            db.session.add(
                UserAchievement(user_id=user.id, achievement_id=achievement.id)
            )
            newly_unlocked.append(achievement)

    return newly_unlocked


def complete_mission_workflow(user: User, mission: Mission) -> dict:
    """Execute the full mission completion pipeline atomically on the backend.

    1. Mark mission completed (only once)
    2. Award mission XP (backend-calculated)
    3. Update streak and award 7-day streak bonus if earned
    4. Award daily all-missions bonus if earned
    5. Check and unlock achievements
    """
    if mission.user_id != user.id:
        raise PermissionError("Unauthorized mission access.")

    if mission.status == "completed" or mission.xp_awarded:
        return {
            "already_completed": True,
            "xp_gained": 0,
            "bonuses": [],
            "new_level": None,
            "unlocked_achievements": [],
        }

    now = utc_now()
    today = now.date()
    progress, _ = ensure_user_stats(user)

    mission.status = "completed"
    mission.completed_at = now
    mission.xp_reward = get_mission_xp(mission.difficulty)
    mission.xp_awarded = True
    progress.completed_missions_count += 1

    xp_gained = 0
    bonuses: list[str] = []
    highest_new_level: int | None = None

    awarded, lvl = award_xp(
        user=user,
        amount=mission.xp_reward,
        source_type="mission",
        source_id=mission.id,
        reference_key=f"mission:{mission.id}",
        description=f"Completed mission: {mission.title}",
    )
    if awarded:
        xp_gained += mission.xp_reward
        if lvl:
            highest_new_level = lvl

    # Streak update
    current_streak, hit_seven = update_streak_for_completion(user, today)
    if hit_seven:
        streak_start = today - timedelta(days=6)
        bonus_awarded, lvl = award_xp(
            user=user,
            amount=STREAK_7_DAY_BONUS_XP,
            source_type="streak_7_bonus",
            source_id=None,
            reference_key=f"streak_7:{streak_start.isoformat()}",
            description="7-Day Streak Milestone Bonus!",
        )
        if bonus_awarded:
            xp_gained += STREAK_7_DAY_BONUS_XP
            bonuses.append(f"+{STREAK_7_DAY_BONUS_XP} XP 7-Day Streak Bonus")
            if lvl:
                highest_new_level = lvl

    # Daily all-missions bonus
    if _is_eligible_daily_bonus(user.id, today):
        daily_awarded, lvl = award_xp(
            user=user,
            amount=DAILY_ALL_MISSIONS_BONUS_XP,
            source_type="daily_bonus",
            source_id=None,
            reference_key=f"daily_all:{today.isoformat()}",
            description=f"Completed all daily missions for {today.isoformat()}",
        )
        if daily_awarded:
            xp_gained += DAILY_ALL_MISSIONS_BONUS_XP
            bonuses.append(f"+{DAILY_ALL_MISSIONS_BONUS_XP} XP Daily Completion Bonus")
            if lvl:
                highest_new_level = lvl

    unlocked = evaluate_and_unlock_achievements(user, completed_mission=mission)
    db.session.commit()

    return {
        "already_completed": False,
        "xp_gained": xp_gained,
        "bonuses": bonuses,
        "current_streak": current_streak,
        "new_level": highest_new_level,
        "unlocked_achievements": unlocked,
    }
