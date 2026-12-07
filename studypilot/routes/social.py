"""Social routes: friends, public friend profiles, leaderboards, and challenges."""

from datetime import timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func

from studypilot.extensions import db
from studypilot.models import (
    Challenge,
    ChallengeParticipant,
    Friendship,
    User,
    UserAchievement,
    utc_now,
)
from studypilot.services.gamification import (
    CHALLENGE_WIN_BONUS_XP,
    effective_current_streak,
    ensure_user_stats,
)
from studypilot.services.social import (
    CHALLENGE_TYPES,
    are_friends,
    get_accepted_friends,
    get_friendship_between,
    get_overall_leaderboard,
    get_received_requests,
    get_sent_requests,
    get_weekly_leaderboard,
    refresh_challenge_state,
)
from studypilot.utils import login_required

social_bp = Blueprint("social", __name__)


# ---------------------------------------------------------------------------
# Friends
# ---------------------------------------------------------------------------


@social_bp.route("/friends")
@login_required
def friends():
    """Friends hub: search students, manage requests, and view friends list."""
    user = g.current_user
    search_query = request.args.get("q", "").strip()

    accepted_friends = get_accepted_friends(user.id)
    received_requests = get_received_requests(user.id)
    sent_requests = get_sent_requests(user.id)

    search_results = []
    if search_query:
        matches = (
            User.query.filter(
                User.id != user.id,
                func.lower(User.username).contains(search_query.lower()),
            )
            .order_by(User.username.asc())
            .limit(15)
            .all()
        )
        for match in matches:
            rel = get_friendship_between(user.id, match.id)
            search_results.append(
                {
                    "user": match,
                    "relationship": rel,
                }
            )

    return render_template(
        "friends.html",
        search_query=search_query,
        search_results=search_results,
        accepted_friends=accepted_friends,
        received_requests=received_requests,
        sent_requests=sent_requests,
    )


@social_bp.route("/friends/request/<int:target_id>", methods=["POST"])
@login_required
def send_friend_request(target_id: int):
    """Send a friend request to another student."""
    user = g.current_user
    if target_id == user.id:
        flash("You cannot send a friend request to yourself.", "warning")
        return redirect(url_for("social.friends"))

    target = db.session.get(User, target_id)
    if target is None:
        abort(404)

    existing = get_friendship_between(user.id, target.id)
    if existing is not None:
        if existing.status == "accepted":
            flash(f"You and @{target.username} are already friends.", "info")
        elif existing.status == "pending":
            flash(f"A friend request with @{target.username} is already pending.", "info")
        elif existing.status == "rejected":
            existing.requester_id = user.id
            existing.addressee_id = target.id
            existing.status = "pending"
            existing.created_at = utc_now()
            existing.responded_at = None
            db.session.commit()
            flash(f"Friend request sent to @{target.username}.", "success")
        return redirect(url_for("social.friends", q=request.form.get("q", "")))

    friendship = Friendship(
        requester_id=user.id,
        addressee_id=target.id,
        status="pending",
    )
    db.session.add(friendship)
    db.session.commit()
    flash(f"Friend request sent to @{target.username}.", "success")
    return redirect(url_for("social.friends", q=request.form.get("q", "")))


@social_bp.route("/friends/requests/<int:friendship_id>/accept", methods=["POST"])
@login_required
def accept_friend_request(friendship_id: int):
    """Accept an incoming pending friend request."""
    friendship = db.session.get(Friendship, friendship_id)
    if friendship is None:
        abort(404)
    if friendship.addressee_id != g.current_user.id:
        abort(403)
    if friendship.status != "pending":
        flash("This friend request has already been handled.", "info")
        return redirect(url_for("social.friends"))

    friendship.status = "accepted"
    friendship.responded_at = utc_now()
    db.session.commit()
    flash(f"You are now friends with @{friendship.requester.username}!", "success")
    return redirect(url_for("social.friends"))


@social_bp.route("/friends/requests/<int:friendship_id>/reject", methods=["POST"])
@login_required
def reject_friend_request(friendship_id: int):
    """Reject an incoming pending friend request."""
    friendship = db.session.get(Friendship, friendship_id)
    if friendship is None:
        abort(404)
    if friendship.addressee_id != g.current_user.id:
        abort(403)
    if friendship.status != "pending":
        flash("This friend request has already been handled.", "info")
        return redirect(url_for("social.friends"))

    friendship.status = "rejected"
    friendship.responded_at = utc_now()
    db.session.commit()
    flash("Friend request declined.", "info")
    return redirect(url_for("social.friends"))


@social_bp.route("/friends/requests/<int:friendship_id>/cancel", methods=["POST"])
@login_required
def cancel_friend_request(friendship_id: int):
    """Cancel an outgoing pending friend request."""
    friendship = db.session.get(Friendship, friendship_id)
    if friendship is None:
        abort(404)
    if friendship.requester_id != g.current_user.id:
        abort(403)
    if friendship.status == "pending":
        db.session.delete(friendship)
        db.session.commit()
        flash("Friend request cancelled.", "info")
    return redirect(url_for("social.friends"))


@social_bp.route("/friends/remove/<int:friendship_id>", methods=["POST"])
@login_required
def remove_friend(friendship_id: int):
    """Remove an existing friend."""
    friendship = db.session.get(Friendship, friendship_id)
    if friendship is None:
        abort(404)
    if g.current_user.id not in (friendship.requester_id, friendship.addressee_id):
        abort(403)

    db.session.delete(friendship)
    db.session.commit()
    flash("Friend removed from your friends list.", "info")
    return redirect(url_for("social.friends"))


@social_bp.route("/friends/<username>")
@login_required
def friend_profile(username: str):
    """View a student's public profile and compare XP/levels (never exposes email)."""
    target = User.query.filter(func.lower(User.username) == username.lower()).first()
    if target is None:
        abort(404)

    if target.id == g.current_user.id:
        return redirect(url_for("profile.index"))

    me_progress, _ = ensure_user_stats(g.current_user)
    target_progress, target_streak = ensure_user_stats(target)
    live_streak = effective_current_streak(target_streak)
    badges = (
        UserAchievement.query.filter_by(user_id=target.id)
        .order_by(UserAchievement.unlocked_at.desc())
        .all()
    )
    rel = get_friendship_between(g.current_user.id, target.id)

    return render_template(
        "friend_profile.html",
        target=target,
        target_progress=target_progress,
        target_streak=target_streak,
        live_streak=live_streak,
        badges=badges,
        relationship=rel,
        me_progress=me_progress,
        xp_diff=target_progress.total_xp - me_progress.total_xp,
        level_diff=target_progress.current_level - me_progress.current_level,
    )


# ---------------------------------------------------------------------------
# Leaderboard
# ---------------------------------------------------------------------------


@social_bp.route("/leaderboard")
@login_required
def leaderboard():
    """Display Weekly and Overall leaderboards calculated from real DB records."""
    tab = request.args.get("tab", "weekly").strip().lower()
    if tab not in ("weekly", "overall"):
        tab = "weekly"

    weekly_rows = get_weekly_leaderboard()
    overall_rows = get_overall_leaderboard()

    return render_template(
        "leaderboard.html",
        active_tab=tab,
        weekly_rows=weekly_rows,
        overall_rows=overall_rows,
    )


# ---------------------------------------------------------------------------
# Friend Challenges
# ---------------------------------------------------------------------------


@social_bp.route("/challenges")
@login_required
def challenges():
    """List active, invited, and completed friend challenges."""
    user = g.current_user
    accepted_friends = get_accepted_friends(user.id)

    my_participations = (
        ChallengeParticipant.query.filter_by(user_id=user.id)
        .order_by(ChallengeParticipant.created_at.desc())
        .all()
    )

    invited_items = []
    active_items = []
    completed_items = []

    for part in my_participations:
        challenge = part.challenge
        refresh_challenge_state(challenge)

    db.session.commit()

    for part in my_participations:
        challenge = part.challenge
        if part.status == "invited" and challenge.status == "active":
            invited_items.append((challenge, part))
        elif part.status == "accepted" and challenge.status == "active":
            active_items.append((challenge, part))
        elif challenge.status == "completed" and part.status != "declined":
            completed_items.append((challenge, part))

    return render_template(
        "challenges.html",
        challenge_types=CHALLENGE_TYPES,
        accepted_friends=accepted_friends,
        invited_items=invited_items,
        active_items=active_items,
        completed_items=completed_items,
        reward_xp=CHALLENGE_WIN_BONUS_XP,
    )


@social_bp.route("/challenges/create", methods=["POST"])
@login_required
def create_challenge():
    """Create a new challenge and invite selected friends."""
    user = g.current_user
    challenge_type = request.form.get("challenge_type", "").strip()
    custom_title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    raw_friend_ids = request.form.getlist("friend_ids")

    spec = CHALLENGE_TYPES.get(challenge_type)
    if spec is None:
        flash("Please choose a valid challenge type.", "danger")
        return redirect(url_for("social.challenges"))

    friend_ids: list[int] = []
    for raw_id in raw_friend_ids:
        try:
            fid = int(raw_id)
        except ValueError:
            continue
        if fid != user.id and are_friends(user.id, fid) and fid not in friend_ids:
            friend_ids.append(fid)

    if not friend_ids:
        flash("Please invite at least one friend from your friends list.", "danger")
        return redirect(url_for("social.challenges"))

    now = utc_now()
    challenge = Challenge(
        creator_id=user.id,
        title=custom_title[:150] if custom_title else spec["label"],
        description=description or spec["description"],
        challenge_type=challenge_type,
        goal_target=spec["goal_target"],
        metric=spec["metric"],
        start_date=now,
        end_date=now + timedelta(days=spec["duration_days"]),
        status="active",
        reward_xp=CHALLENGE_WIN_BONUS_XP,
    )
    db.session.add(challenge)
    db.session.flush()

    # Creator is automatically accepted
    db.session.add(
        ChallengeParticipant(
            challenge_id=challenge.id,
            user_id=user.id,
            status="accepted",
            joined_at=now,
        )
    )
    for fid in friend_ids:
        db.session.add(
            ChallengeParticipant(
                challenge_id=challenge.id,
                user_id=fid,
                status="invited",
            )
        )

    db.session.commit()
    flash(f"Challenge '{challenge.title}' created and invitations sent!", "success")
    return redirect(url_for("social.challenges"))


@social_bp.route("/challenges/<int:challenge_id>/respond", methods=["POST"])
@login_required
def respond_challenge(challenge_id: int):
    """Accept or decline a challenge invitation."""
    action = request.form.get("action", "").strip().lower()
    participant = ChallengeParticipant.query.filter_by(
        challenge_id=challenge_id, user_id=g.current_user.id
    ).first()

    if participant is None:
        abort(404)

    if participant.status != "invited":
        flash("You have already responded to this challenge invitation.", "info")
        return redirect(url_for("social.challenges"))

    if participant.challenge.status != "active":
        flash("This challenge has already ended.", "warning")
        return redirect(url_for("social.challenges"))

    if action == "accept":
        participant.status = "accepted"
        participant.joined_at = utc_now()
        db.session.commit()
        flash(f"Joined challenge: {participant.challenge.title}!", "success")
    elif action == "decline":
        participant.status = "declined"
        db.session.commit()
        flash("Challenge invitation declined.", "info")
    else:
        flash("Invalid action.", "danger")

    return redirect(url_for("social.challenges"))
