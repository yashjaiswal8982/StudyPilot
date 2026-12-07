"""Social features service: friends, leaderboards, and friend challenges."""

from datetime import datetime, timedelta

from sqlalchemy import func, or_

from studypilot.extensions import db
from studypilot.models import (
    Challenge,
    ChallengeParticipant,
    Friendship,
    Mission,
    User,
    UserProgress,
    XPTransaction,
    utc_now,
)
from studypilot.services.gamification import CHALLENGE_WIN_BONUS_XP, award_xp

CHALLENGE_TYPES = {
    "missions_5_in_7_days": {
        "label": "Complete 5 Missions in 7 Days",
        "description": "Race your friends to complete 5 academic missions within 7 days.",
        "metric": "missions",
        "goal_target": 5,
        "duration_days": 7,
    },
    "highest_xp_3_days": {
        "label": "Earn the Highest XP in 3 Days",
        "description": "Out-grind your friends by earning the most XP over a 3-day sprint.",
        "metric": "xp",
        "goal_target": None,
        "duration_days": 3,
    },
    "missions_10_in_7_days": {
        "label": "Complete 10 Missions Within One Week",
        "description": "High-volume weekly grind: first or highest to 10 completed missions wins.",
        "metric": "missions",
        "goal_target": 10,
        "duration_days": 7,
    },
}


def current_week_start() -> datetime:
    """Return Monday 00:00:00 UTC of the current week."""
    today = utc_now().date()
    monday = today - timedelta(days=today.weekday())
    return datetime(monday.year, monday.month, monday.day)


def get_weekly_leaderboard(limit: int | None = None) -> list[dict]:
    """Rank all registered students by XP earned in the current week."""
    week_start = current_week_start()

    weekly_sub = (
        db.session.query(
            XPTransaction.user_id.label("user_id"),
            func.coalesce(func.sum(XPTransaction.amount), 0).label("weekly_xp"),
        )
        .filter(XPTransaction.created_at >= week_start)
        .group_by(XPTransaction.user_id)
        .subquery()
    )

    weekly_col = func.coalesce(weekly_sub.c.weekly_xp, 0)
    total_col = func.coalesce(UserProgress.total_xp, 0)
    level_col = func.coalesce(UserProgress.current_level, 1)

    query = (
        db.session.query(User, level_col, total_col, weekly_col)
        .outerjoin(UserProgress, UserProgress.user_id == User.id)
        .outerjoin(weekly_sub, weekly_sub.c.user_id == User.id)
        .order_by(weekly_col.desc(), total_col.desc(), User.username.asc())
    )
    if limit is not None:
        query = query.limit(limit)

    rows = query.all()
    return [
        {
            "rank": idx,
            "user": user,
            "level": int(level),
            "total_xp": int(total_xp),
            "weekly_xp": int(weekly_xp),
        }
        for idx, (user, level, total_xp, weekly_xp) in enumerate(rows, start=1)
    ]


def get_overall_leaderboard(limit: int | None = None) -> list[dict]:
    """Rank all registered students by lifetime XP."""
    total_col = func.coalesce(UserProgress.total_xp, 0)
    level_col = func.coalesce(UserProgress.current_level, 1)
    missions_col = func.coalesce(UserProgress.completed_missions_count, 0)

    query = (
        db.session.query(User, level_col, total_col, missions_col)
        .outerjoin(UserProgress, UserProgress.user_id == User.id)
        .order_by(total_col.desc(), level_col.desc(), User.username.asc())
    )
    if limit is not None:
        query = query.limit(limit)

    rows = query.all()
    return [
        {
            "rank": idx,
            "user": user,
            "level": int(level),
            "total_xp": int(total_xp),
            "completed_missions": int(missions_count),
        }
        for idx, (user, level, total_xp, missions_count) in enumerate(rows, start=1)
    ]


def get_friendship_between(user_a_id: int, user_b_id: int) -> Friendship | None:
    """Return any Friendship record between two users regardless of direction."""
    return Friendship.query.filter(
        or_(
            (Friendship.requester_id == user_a_id) & (Friendship.addressee_id == user_b_id),
            (Friendship.requester_id == user_b_id) & (Friendship.addressee_id == user_a_id),
        )
    ).first()


def are_friends(user_a_id: int, user_b_id: int) -> bool:
    """Return True if two users have an accepted friendship."""
    friendship = get_friendship_between(user_a_id, user_b_id)
    return friendship is not None and friendship.status == "accepted"


def get_accepted_friends(user_id: int) -> list[tuple[Friendship, User]]:
    """Return list of (Friendship, friend_User) for accepted friends."""
    rows = Friendship.query.filter(
        Friendship.status == "accepted",
        or_(Friendship.requester_id == user_id, Friendship.addressee_id == user_id),
    ).all()

    friends: list[tuple[Friendship, User]] = []
    for row in rows:
        other = row.addressee if row.requester_id == user_id else row.requester
        friends.append((row, other))
    friends.sort(key=lambda pair: pair[1].username.lower())
    return friends


def get_received_requests(user_id: int) -> list[Friendship]:
    """Return pending incoming friend requests for a user."""
    return (
        Friendship.query.filter_by(addressee_id=user_id, status="pending")
        .order_by(Friendship.created_at.desc())
        .all()
    )


def get_sent_requests(user_id: int) -> list[Friendship]:
    """Return pending outgoing friend requests sent by a user."""
    return (
        Friendship.query.filter_by(requester_id=user_id, status="pending")
        .order_by(Friendship.created_at.desc())
        .all()
    )


def refresh_challenge_state(challenge: Challenge) -> None:
    """Recompute participant progress from real database activity and finalize if done."""
    now = utc_now()
    accepted = [p for p in challenge.participants if p.status == "accepted"]

    for participant in accepted:
        window_start = max(challenge.start_date, participant.joined_at or challenge.start_date)
        if challenge.metric == "missions":
            value = (
                Mission.query.filter(
                    Mission.user_id == participant.user_id,
                    Mission.status == "completed",
                    Mission.completed_at >= window_start,
                    Mission.completed_at <= challenge.end_date,
                ).count()
            )
        else:
            value = (
                db.session.query(func.coalesce(func.sum(XPTransaction.amount), 0))
                .filter(
                    XPTransaction.user_id == participant.user_id,
                    XPTransaction.created_at >= window_start,
                    XPTransaction.created_at <= challenge.end_date,
                )
                .scalar()
                or 0
            )
        participant.progress_value = int(value)

    if challenge.status != "active":
        return

    goal_reached = (
        challenge.goal_target is not None
        and len(accepted) >= 2
        and any(p.progress_value >= challenge.goal_target for p in accepted)
    )
    time_expired = now >= challenge.end_date

    if not goal_reached and not time_expired:
        return

    # Finalize challenge
    challenge.status = "completed"

    if len(accepted) >= 2:
        # Pick highest progress > 0; tie-breaker favors earlier join / lower user id
        ranked = sorted(
            [p for p in accepted if p.progress_value > 0],
            key=lambda p: (-p.progress_value, p.joined_at or challenge.created_at, p.user_id),
        )
        if ranked:
            winner_participant = ranked[0]
            challenge.winner_id = winner_participant.user_id
            if not challenge.reward_distributed:
                awarded, _ = award_xp(
                    user=winner_participant.user,
                    amount=challenge.reward_xp or CHALLENGE_WIN_BONUS_XP,
                    source_type="challenge_win",
                    source_id=challenge.id,
                    reference_key=f"challenge_win:{challenge.id}",
                    description=f"Won friend challenge: {challenge.title}",
                )
                if awarded:
                    challenge.reward_distributed = True
