"""Tests for friends, public profiles, leaderboards, challenges, settings, and demo seeding."""

from datetime import timedelta

from studypilot.extensions import db
from studypilot.models import Challenge, Friendship, Mission, User, utc_now
from studypilot.services.gamification import complete_mission_workflow
from studypilot.services.seed import seed_demo_data
from tests.conftest import extract_csrf, login_user, register_user


def test_friend_request_workflow_privacy_and_authorization(app, client):
    """Verify friend search, request, authorization checks, accept/remove, and email privacy."""
    register_user(client, username="alice_s", email="alice.secret@example.edu", full_name="Alice Stone")
    client.post("/logout", data={"csrf_token": extract_csrf(client.get("/dashboard"))})

    register_user(client, username="bob_m", email="bob.secret@example.edu", full_name="Bob Miller")

    with app.app_context():
        alice = User.query.filter_by(username="alice_s").first()
        bob = User.query.filter_by(username="bob_m").first()
        alice_id, bob_id = alice.id, bob.id

    # Bob searches for Alice and sends friend request
    friends_page = client.get("/friends?q=alice")
    assert "alice_s" in friends_page.get_data(as_text=True)
    token_bob = extract_csrf(friends_page)

    client.post(f"/friends/request/{alice_id}", data={"csrf_token": token_bob})
    # Duplicate request must not create a second Friendship row
    client.post(f"/friends/request/{alice_id}", data={"csrf_token": token_bob})

    with app.app_context():
        assert Friendship.query.count() == 1
        req_id = Friendship.query.first().id

    # Bob (requester) cannot accept his own sent request
    assert (
        client.post(f"/friends/requests/{req_id}/accept", data={"csrf_token": token_bob}).status_code
        == 403
    )

    # Public profile of Alice must NOT expose Alice's email
    pub_alice = client.get("/friends/alice_s")
    assert pub_alice.status_code == 200
    assert "alice.secret@example.edu" not in pub_alice.get_data(as_text=True)

    # Alice logs in and accepts
    client.post("/logout", data={"csrf_token": extract_csrf(client.get("/dashboard"))})
    login_user(client, identifier="alice_s", password="StrongPass123!")
    token_alice = extract_csrf(client.get("/friends"))
    client.post(f"/friends/requests/{req_id}/accept", data={"csrf_token": token_alice})

    with app.app_context():
        assert db.session.get(Friendship, req_id).status == "accepted"

    # Remove friend
    client.post(f"/friends/remove/{req_id}", data={"csrf_token": token_alice})
    with app.app_context():
        assert Friendship.query.count() == 0


def test_leaderboard_weekly_and_overall_rankings(app, client):
    """Leaderboard ranks users by actual XP transactions and highlights logged-in user."""
    register_user(client, username="leader_one", email="l1@example.edu")
    with app.app_context():
        u1 = User.query.filter_by(username="leader_one").first()
        m1 = Mission(user_id=u1.id, title="Hard", difficulty="Hard", xp_reward=50)
        db.session.add(m1)
        db.session.flush()
        complete_mission_workflow(u1, m1)

    client.post("/logout", data={"csrf_token": extract_csrf(client.get("/dashboard"))})
    register_user(client, username="leader_two", email="l2@example.edu")

    weekly = client.get("/leaderboard?tab=weekly").get_data(as_text=True).split("<tbody>", 1)[1]
    overall = client.get("/leaderboard?tab=overall").get_data(as_text=True).split("<tbody>", 1)[1]
    assert weekly.index("leader_one") < weekly.index("leader_two")
    assert overall.index("leader_one") < overall.index("leader_two")
    assert "You" in weekly


def test_friend_challenge_creation_progress_and_winner_bonus(app, client):
    """Friends can create/accept challenges, track progress, and award +30 XP once."""
    register_user(client, username="challenger_1", email="c1@example.edu")
    client.post("/logout", data={"csrf_token": extract_csrf(client.get("/dashboard"))})
    register_user(client, username="challenger_2", email="c2@example.edu")

    with app.app_context():
        u1 = User.query.filter_by(username="challenger_1").first()
        u2 = User.query.filter_by(username="challenger_2").first()
        db.session.add(Friendship(requester_id=u1.id, addressee_id=u2.id, status="accepted"))
        db.session.commit()
        u1_id = u1.id

    # u2 creates a 5-mission challenge inviting u1
    token_u2 = extract_csrf(client.get("/challenges"))
    client.post(
        "/challenges/create",
        data={
            "csrf_token": token_u2,
            "challenge_type": "missions_5_in_7_days",
            "title": "Midterm Duel",
            "friend_ids": [str(u1_id)],
        },
    )

    with app.app_context():
        challenge_id = Challenge.query.filter_by(title="Midterm Duel").first().id

    # u1 logs in and accepts challenge
    client.post("/logout", data={"csrf_token": extract_csrf(client.get("/dashboard"))})
    login_user(client, identifier="challenger_1", password="StrongPass123!")
    token_u1 = extract_csrf(client.get("/challenges"))
    client.post(
        f"/challenges/{challenge_id}/respond",
        data={"csrf_token": token_u1, "action": "accept"},
    )

    # u1 completes 5 missions to win the challenge
    with app.app_context():
        u1 = User.query.filter_by(username="challenger_1").first()
        for i in range(5):
            m = Mission(user_id=u1.id, title=f"Duel Task {i}", difficulty="Easy", xp_reward=10)
            db.session.add(m)
            db.session.flush()
            complete_mission_workflow(u1, m)

    # Viewing /challenges evaluates winner and awards +30 bonus XP exactly once
    resp1 = client.get("/challenges")
    assert "Winner: @challenger_1" in resp1.get_data(as_text=True)

    # Second visit must NOT duplicate the +30 XP reward
    client.get("/challenges")
    with app.app_context():
        u1 = User.query.filter_by(username="challenger_1").first()
        challenge = db.session.get(Challenge, challenge_id)
        assert challenge.status == "completed"
        assert challenge.winner_id == u1.id
        assert challenge.reward_distributed is True
        # 5*10 (50) + 20 (daily bonus) + 30 (challenge win) = 100 XP
        assert u1.progress.total_xp == 100


def test_profile_and_settings_updates(app, client):
    """Profile editing and password changes persist and validate properly."""
    register_user(client, username="prof_user", email="prof@example.edu", password="OldPassword1!")
    settings_page = client.get("/settings")
    token = extract_csrf(settings_page)

    client.post(
        "/settings/profile",
        data={
            "csrf_token": token,
            "full_name": "Professor Student",
            "username": "prof_user_v2",
            "email": "prof.v2@example.edu",
            "bio": "Focused on daily sprints.",
            "avatar_color": "#3b82f6",
        },
    )
    client.post(
        "/settings/password",
        data={
            "csrf_token": token,
            "current_password": "OldPassword1!",
            "new_password": "NewPassword9!",
            "confirm_password": "NewPassword9!",
        },
    )

    profile_html = client.get("/profile").get_data(as_text=True)
    assert "Professor Student" in profile_html
    assert "prof_user_v2" in profile_html
    assert "Focused on daily sprints." in profile_html

    # Verify new password works on login
    client.post("/logout", data={"csrf_token": token})
    res = login_user(client, identifier="prof_user_v2", password="NewPassword9!")
    assert res.status_code == 302


def test_demo_seeding_is_idempotent(app):
    """Running seed_demo_data twice inserts demo accounts only once."""
    with app.app_context():
        first = seed_demo_data()
        second = seed_demo_data()
        assert first is True
        assert second is False
        assert User.query.filter_by(username="alex_rivera").count() == 1
        assert User.query.count() == 4


def test_all_authenticated_pages_render_with_demo_data(app, client):
    """Verify every sidebar page renders cleanly (HTTP 200) with real seeded demo data."""
    with app.app_context():
        seed_demo_data()

    login_resp = login_user(client, identifier="alex_rivera", password="DemoUser123!")
    assert login_resp.status_code == 302

    for path in (
        "/dashboard",
        "/missions/",
        "/achievements/",
        "/leaderboard",
        "/leaderboard?tab=overall",
        "/friends",
        "/friends/maya_lin",
        "/challenges",
        "/profile",
        "/settings",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Unexpected status {resp.status_code} for {path}"

    assert client.get("/nonexistent-page").status_code == 404
