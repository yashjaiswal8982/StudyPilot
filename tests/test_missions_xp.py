"""Tests for missions, XP, levels, daily streaks, achievements, and dashboard."""

from datetime import datetime, timedelta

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
from studypilot.services.gamification import (
    calculate_level_for_xp,
    complete_mission_workflow,
    effective_current_streak,
    update_streak_for_completion,
    xp_required_for_level,
)
from tests.conftest import extract_csrf, register_user


def test_level_thresholds_and_progression():
    """Verify level XP thresholds match the specification and scale beyond Level 6."""
    assert xp_required_for_level(1) == 0
    assert xp_required_for_level(2) == 100
    assert xp_required_for_level(3) == 250
    assert xp_required_for_level(4) == 450
    assert xp_required_for_level(5) == 700
    assert xp_required_for_level(6) == 1000
    assert xp_required_for_level(7) == 1350

    assert calculate_level_for_xp(0) == 1
    assert calculate_level_for_xp(99) == 1
    assert calculate_level_for_xp(100) == 2
    assert calculate_level_for_xp(1000) == 6
    assert calculate_level_for_xp(1350) == 7


def test_mission_crud_filtering_sorting_and_xp_security(app, client):
    """Students can create/edit/filter/sort/complete/delete missions without tampering with XP."""
    register_user(client, username="mission_hero", email="hero@example.edu")
    missions_page = client.get("/missions/")
    token = extract_csrf(missions_page)

    # Create missions of varying difficulties and deadlines (even if client sends forged xp_reward)
    now = utc_now()
    later = (now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    sooner = (now + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")

    client.post(
        "/missions/create",
        data={
            "csrf_token": token,
            "title": "Hard Algorithms Set",
            "description": "Graph traversal problems",
            "category": "Assignment",
            "difficulty": "Hard",
            "xp_reward": "9999",  # Must be ignored by backend
            "deadline": later,
        },
        follow_redirects=True,
    )
    client.post(
        "/missions/create",
        data={
            "csrf_token": token,
            "title": "Easy Flashcards",
            "description": "Quick review",
            "category": "Study",
            "difficulty": "Easy",
            "deadline": sooner,
        },
        follow_redirects=True,
    )

    with app.app_context():
        hard_m = Mission.query.filter_by(title="Hard Algorithms Set").first()
        easy_m = Mission.query.filter_by(title="Easy Flashcards").first()
        assert hard_m.xp_reward == 50
        assert easy_m.xp_reward == 10
        hard_id = hard_m.id
        easy_id = easy_m.id

    # Filter by difficulty
    filtered = client.get("/missions/?difficulty=Hard")
    body = filtered.get_data(as_text=True)
    assert "Hard Algorithms Set" in body
    assert "Easy Flashcards" not in body

    # Sort by deadline ascending (Easy Flashcards is sooner)
    sorted_resp = client.get("/missions/?sort=deadline_asc")
    sorted_body = sorted_resp.get_data(as_text=True)
    assert sorted_body.index("Easy Flashcards") < sorted_body.index("Hard Algorithms Set")

    # Edit pending mission
    detail_page = client.get(f"/missions/{easy_id}")
    token = extract_csrf(detail_page)
    client.post(
        f"/missions/{easy_id}/edit",
        data={
            "csrf_token": token,
            "title": "Medium Flashcards Updated",
            "description": "Expanded notes",
            "category": "Exam Preparation",
            "difficulty": "Medium",
            "deadline": sooner,
        },
    )
    with app.app_context():
        updated = db.session.get(Mission, easy_id)
        assert updated.title == "Medium Flashcards Updated"
        assert updated.difficulty == "Medium"
        assert updated.xp_reward == 25

    # Complete Hard mission (+50 XP) and verify duplicate completion gives no extra XP
    token = extract_csrf(client.get(f"/missions/{hard_id}"))
    comp1 = client.post(f"/missions/{hard_id}/complete", data={"csrf_token": token}, follow_redirects=True)
    assert "Earned +50 XP" in comp1.get_data(as_text=True)

    comp2 = client.post(f"/missions/{hard_id}/complete", data={"csrf_token": token}, follow_redirects=True)
    assert "already been completed" in comp2.get_data(as_text=True)

    with app.app_context():
        user = User.query.filter_by(username="mission_hero").first()
        assert user.progress.total_xp == 50
        assert user.progress.completed_missions_count == 1
        # Unlock First Mission and Early Bird
        unlocked_codes = {ua.achievement.code for ua in user.user_achievements}
        assert "first_mission" in unlocked_codes
        assert "early_bird" in unlocked_codes

    # Deleting completed mission must NOT remove previously earned XP
    token = extract_csrf(client.get(f"/missions/{hard_id}"))
    client.post(f"/missions/{hard_id}/delete", data={"csrf_token": token})
    with app.app_context():
        user = User.query.filter_by(username="mission_hero").first()
        assert db.session.get(Mission, hard_id) is None
        assert user.progress.total_xp == 50
        assert XPTransaction.query.filter_by(user_id=user.id).count() == 1


def test_mission_ownership_isolation(app, client):
    """Users must not view, edit, complete, or delete another user's missions."""
    register_user(client, username="owner_a", email="a@example.edu")
    token = extract_csrf(client.get("/missions/"))
    client.post(
        "/missions/create",
        data={
            "csrf_token": token,
            "title": "Private Mission",
            "category": "Study",
            "difficulty": "Easy",
        },
    )
    with app.app_context():
        mission_id = Mission.query.filter_by(title="Private Mission").first().id

    # Logout owner_a and register user_b
    client.post("/logout", data={"csrf_token": extract_csrf(client.get("/dashboard"))})
    register_user(client, username="intruder_b", email="b@example.edu")
    token_b = extract_csrf(client.get("/missions/"))

    assert client.get(f"/missions/{mission_id}").status_code == 403
    assert client.post(f"/missions/{mission_id}/complete", data={"csrf_token": token_b}).status_code == 403
    assert client.post(f"/missions/{mission_id}/delete", data={"csrf_token": token_b}).status_code == 403


def test_daily_bonus_awarded_once_per_day(app, client):
    """Completing all eligible daily missions awards +20 XP once per calendar day."""
    register_user(client, username="daily_grinder", email="daily@example.edu")
    with app.app_context():
        user = User.query.filter_by(username="daily_grinder").first()
        now = utc_now()
        m1 = Mission(user_id=user.id, title="Task 1", difficulty="Easy", xp_reward=10, deadline=now + timedelta(hours=1))
        m2 = Mission(user_id=user.id, title="Task 2", difficulty="Easy", xp_reward=10, deadline=now + timedelta(hours=2))
        db.session.add_all([m1, m2])
        db.session.flush()

        res1 = complete_mission_workflow(user, m1)
        assert res1["xp_gained"] == 10  # m2 is still pending

        res2 = complete_mission_workflow(user, m2)
        assert res2["xp_gained"] == 30  # 10 XP + 20 XP daily bonus

        # Adding and completing a 3rd mission today must NOT grant daily bonus a second time
        m3 = Mission(user_id=user.id, title="Task 3", difficulty="Easy", xp_reward=10, deadline=now + timedelta(hours=3))
        db.session.add(m3)
        db.session.flush()
        res3 = complete_mission_workflow(user, m3)
        assert res3["xp_gained"] == 10
        assert user.progress.total_xp == 50


def test_streak_consecutive_same_day_reset_and_7day_bonus(app, client):
    """Verify streak increments once per day, resets on missed day, and unlocks 3/7-day badges."""
    register_user(client, username="streaker", email="streak@example.edu")
    with app.app_context():
        user = User.query.filter_by(username="streaker").first()
        start = datetime(2026, 1, 1).date()

        # Day 1, twice on same day -> streak remains 1
        c1, _ = update_streak_for_completion(user, start)
        c1_dup, _ = update_streak_for_completion(user, start)
        assert c1 == 1 and c1_dup == 1

        # Consecutive days 2..7 -> reaches 7-day streak
        for offset in range(1, 7):
            streak_val, hit_7 = update_streak_for_completion(user, start + timedelta(days=offset))
        assert streak_val == 7
        assert hit_7 is True
        assert user.streak.longest_streak == 7

        # Missing a full calendar day resets effective streak to 0
        assert effective_current_streak(user.streak, today=start + timedelta(days=8)) == 0

        # Completing after a missed day restarts current_streak at 1 while preserving longest_streak
        restarted, _ = update_streak_for_completion(user, start + timedelta(days=8))
        assert restarted == 1
        assert user.streak.longest_streak == 7


def test_50_missions_and_1000_xp_achievements(app, client):
    """Verify XP Collector (1000 XP) and Mission Master (50 missions) unlock automatically."""
    register_user(client, username="veteran", email="vet@example.edu")
    with app.app_context():
        user = User.query.filter_by(username="veteran").first()
        for i in range(50):
            m = Mission(user_id=user.id, title=f"Mission {i}", difficulty="Medium", xp_reward=25)
            db.session.add(m)
            db.session.flush()
            complete_mission_workflow(user, m)

        unlocked = {ua.achievement.code for ua in UserAchievement.query.filter_by(user_id=user.id).all()}
        assert "xp_collector" in unlocked
        assert "mission_master" in unlocked
        assert user.progress.total_xp >= 1250
        assert user.progress.current_level >= 6
