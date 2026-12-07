"""Database seeding helpers (achievement catalog & fictional demo data)."""

from datetime import timedelta

from sqlalchemy.exc import IntegrityError

from studypilot.extensions import db
from studypilot.models import (
    Achievement,
    Challenge,
    ChallengeParticipant,
    Friendship,
    Mission,
    Streak,
    User,
    UserProgress,
    XPTransaction,
    utc_now,
)
from studypilot.services.gamification import (
    calculate_level_for_xp,
    evaluate_and_unlock_achievements,
)
from studypilot.services.social import refresh_challenge_state

INITIAL_ACHIEVEMENTS = [
    {
        "code": "first_mission",
        "name": "First Mission",
        "description": "Complete your very first academic mission on StudyPilot.",
        "unlock_condition": "Complete 1 mission",
        "icon": "🚀",
        "sort_order": 1,
    },
    {
        "code": "consistency_starter",
        "name": "Consistency Starter",
        "description": "Show up three days in a row and build real momentum.",
        "unlock_condition": "Maintain a 3-day streak",
        "icon": "🔥",
        "sort_order": 2,
    },
    {
        "code": "weekly_warrior",
        "name": "Weekly Warrior",
        "description": "Stay disciplined for a full 7-day academic streak.",
        "unlock_condition": "Maintain a 7-day streak",
        "icon": "🛡️",
        "sort_order": 3,
    },
    {
        "code": "xp_collector",
        "name": "XP Collector",
        "description": "Accumulate 1,000 total XP through consistent effort.",
        "unlock_condition": "Earn 1,000 total XP",
        "icon": "⚡",
        "sort_order": 4,
    },
    {
        "code": "mission_master",
        "name": "Mission Master",
        "description": "Demonstrate elite execution by completing 50 missions.",
        "unlock_condition": "Complete 50 missions",
        "icon": "👑",
        "sort_order": 5,
    },
    {
        "code": "early_bird",
        "name": "Early Bird",
        "description": "Beat the clock by finishing a mission ahead of its deadline.",
        "unlock_condition": "Complete a mission before its deadline",
        "icon": "⏰",
        "sort_order": 6,
    },
]

DEMO_PASSWORD = "DemoUser123!"


def seed_achievements() -> None:
    """Idempotently populate the master achievement catalog."""
    existing_codes = {row[0] for row in db.session.query(Achievement.code).all()}
    added = False
    for item in INITIAL_ACHIEVEMENTS:
        if item["code"] not in existing_codes:
            db.session.add(Achievement(**item))
            added = True
    if added:
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()


def seed_demo_data() -> bool:
    """Create fictional demo students, missions, streaks, friends, and challenges.

    Returns True if demo data was created, or False if it already existed.
    """
    seed_achievements()

    if User.query.filter_by(username="alex_rivera").first() is not None:
        return False

    now = utc_now()
    today = now.date()

    demo_specs = [
        {
            "full_name": "Alex Rivera",
            "username": "alex_rivera",
            "email": "alex.rivera@example.edu",
            "bio": "CS sophomore grinding algorithms, OS, and linear algebra.",
            "avatar_color": "#6366f1",
            "xp": 510,
            "completed_count": 14,
            "current_streak": 4,
            "longest_streak": 5,
            "weekly_xp": 145,
        },
        {
            "full_name": "Maya Lin",
            "username": "maya_lin",
            "email": "maya.lin@example.edu",
            "bio": "Pre-med & data science double minor. Protecting the streak.",
            "avatar_color": "#8b5cf6",
            "xp": 1080,
            "completed_count": 28,
            "current_streak": 8,
            "longest_streak": 12,
            "weekly_xp": 210,
        },
        {
            "full_name": "Sam Patel",
            "username": "sam_patel",
            "email": "sam.patel@example.edu",
            "bio": "Electrical engineering student focused on daily deep work.",
            "avatar_color": "#3b82f6",
            "xp": 290,
            "completed_count": 9,
            "current_streak": 2,
            "longest_streak": 4,
            "weekly_xp": 95,
        },
        {
            "full_name": "Chloe Kim",
            "username": "chloe_kim",
            "email": "chloe.kim@example.edu",
            "bio": "Design & HCI student turning assignments into XP.",
            "avatar_color": "#06b6d4",
            "xp": 135,
            "completed_count": 5,
            "current_streak": 1,
            "longest_streak": 3,
            "weekly_xp": 60,
        },
    ]

    users: dict[str, User] = {}
    for spec in demo_specs:
        user = User(
            full_name=spec["full_name"],
            username=spec["username"],
            email=spec["email"],
            bio=spec["bio"],
            avatar_color=spec["avatar_color"],
        )
        user.set_password(DEMO_PASSWORD)
        db.session.add(user)
        db.session.flush()

        db.session.add(
            UserProgress(
                user_id=user.id,
                total_xp=spec["xp"],
                current_level=calculate_level_for_xp(spec["xp"]),
                completed_missions_count=spec["completed_count"],
            )
        )
        db.session.add(
            Streak(
                user_id=user.id,
                current_streak=spec["current_streak"],
                longest_streak=spec["longest_streak"],
                last_activity_date=today,
            )
        )
        users[spec["username"]] = user

    db.session.flush()

    alex = users["alex_rivera"]
    maya = users["maya_lin"]
    sam = users["sam_patel"]
    chloe = users["chloe_kim"]

    # Sample missions for Alex (mix of pending and completed for today & upcoming)
    alex_missions = [
        Mission(
            user_id=alex.id,
            title="Solve 5 Dynamic Programming Problems",
            description="Practice knapsack and LCS variants before Friday's quiz.",
            category="Exam Preparation",
            difficulty="Hard",
            xp_reward=50,
            deadline=now + timedelta(hours=6),
            status="pending",
        ),
        Mission(
            user_id=alex.id,
            title="Submit Database Normalization Worksheet",
            description="Finish 3NF and BCNF proofs for CS-302.",
            category="Assignment",
            difficulty="Medium",
            xp_reward=25,
            deadline=now + timedelta(days=1, hours=3),
            status="pending",
        ),
        Mission(
            user_id=alex.id,
            title="Review Lecture 6 Flashcards",
            description="25-minute active recall session on CPU scheduling.",
            category="Study",
            difficulty="Easy",
            xp_reward=10,
            deadline=now + timedelta(hours=3),
            status="pending",
        ),
        Mission(
            user_id=alex.id,
            title="Draft StudyPilot Mini-Project Architecture",
            description="Outline database schema and Flask blueprint modules.",
            category="Project",
            difficulty="Hard",
            xp_reward=50,
            deadline=now + timedelta(days=2),
            status="completed",
            completed_at=now - timedelta(hours=2),
            xp_awarded=True,
        ),
        Mission(
            user_id=alex.id,
            title="Summarize Linear Algebra Eigenvalues",
            description="Condense chapter 5 notes into a one-page cheat sheet.",
            category="Study",
            difficulty="Medium",
            xp_reward=25,
            deadline=now + timedelta(days=1),
            status="completed",
            completed_at=now - timedelta(days=1, hours=2),
            xp_awarded=True,
        ),
    ]
    for m in alex_missions:
        db.session.add(m)

    # Sample completed missions for Maya and Sam (for challenge progress & realism)
    maya_m1 = Mission(
        user_id=maya.id,
        title="Biochemistry Pathway Practice Set",
        description="Complete 20 synthesis problems.",
        category="Exam Preparation",
        difficulty="Hard",
        xp_reward=50,
        deadline=now + timedelta(days=1),
        status="completed",
        completed_at=now - timedelta(hours=4),
        xp_awarded=True,
    )
    maya_m2 = Mission(
        user_id=maya.id,
        title="Statistics R Lab Report",
        description="Write hypothesis test conclusions.",
        category="Assignment",
        difficulty="Medium",
        xp_reward=25,
        deadline=now + timedelta(days=2),
        status="completed",
        completed_at=now - timedelta(hours=1),
        xp_awarded=True,
    )
    sam_m1 = Mission(
        user_id=sam.id,
        title="Circuits Nodal Analysis Drills",
        description="Complete problem set 4.",
        category="Study",
        difficulty="Medium",
        xp_reward=25,
        deadline=now + timedelta(days=1),
        status="completed",
        completed_at=now - timedelta(hours=5),
        xp_awarded=True,
    )
    db.session.add_all([maya_m1, maya_m2, sam_m1])
    db.session.flush()

    # Record XP transactions so weekly leaderboard & recent activity match real ledger rows
    for spec in demo_specs:
        u = users[spec["username"]]
        weekly_amt = spec["weekly_xp"]
        earlier_amt = max(0, spec["xp"] - weekly_amt)
        if earlier_amt > 0:
            db.session.add(
                XPTransaction(
                    user_id=u.id,
                    amount=earlier_amt,
                    source_type="mission",
                    reference_key=f"demo:prior:{u.username}",
                    description="Prior academic missions & milestones",
                    created_at=now - timedelta(days=10),
                )
            )
        db.session.add(
            XPTransaction(
                user_id=u.id,
                amount=weekly_amt,
                source_type="mission",
                reference_key=f"demo:weekly:{u.username}",
                description="This week's completed study missions",
                created_at=now - timedelta(hours=2),
            )
        )

    db.session.flush()

    # Evaluate achievements for all demo users based on their seeded stats/missions
    for u in users.values():
        evaluate_and_unlock_achievements(u)

    # Friendships: Alex <-> Maya (accepted), Alex <-> Sam (accepted), Chloe -> Alex (pending)
    db.session.add_all(
        [
            Friendship(
                requester_id=alex.id,
                addressee_id=maya.id,
                status="accepted",
                responded_at=now - timedelta(days=3),
            ),
            Friendship(
                requester_id=sam.id,
                addressee_id=alex.id,
                status="accepted",
                responded_at=now - timedelta(days=2),
            ),
            Friendship(
                requester_id=chloe.id,
                addressee_id=alex.id,
                status="pending",
            ),
        ]
    )

    # Active Challenge between Alex and Maya
    active_challenge = Challenge(
        creator_id=maya.id,
        title="Finals Week Sprint: 5 Missions in 7 Days",
        description="Complete 5 academic missions within 7 days to claim +30 bonus XP.",
        challenge_type="missions_5_in_7_days",
        goal_target=5,
        metric="missions",
        start_date=now - timedelta(days=1),
        end_date=now + timedelta(days=6),
        status="active",
        reward_xp=30,
    )
    db.session.add(active_challenge)
    db.session.flush()
    db.session.add_all(
        [
            ChallengeParticipant(
                challenge_id=active_challenge.id,
                user_id=maya.id,
                status="accepted",
                joined_at=now - timedelta(days=1),
            ),
            ChallengeParticipant(
                challenge_id=active_challenge.id,
                user_id=alex.id,
                status="accepted",
                joined_at=now - timedelta(days=1),
            ),
        ]
    )

    # Pending challenge invitation from Sam to Alex
    invited_challenge = Challenge(
        creator_id=sam.id,
        title="3-Day XP Grind Showdown",
        description="Earn the highest XP in 3 days. Winner takes +30 bonus XP.",
        challenge_type="highest_xp_3_days",
        goal_target=None,
        metric="xp",
        start_date=now - timedelta(hours=3),
        end_date=now + timedelta(days=3),
        status="active",
        reward_xp=30,
    )
    db.session.add(invited_challenge)
    db.session.flush()
    db.session.add_all(
        [
            ChallengeParticipant(
                challenge_id=invited_challenge.id,
                user_id=sam.id,
                status="accepted",
                joined_at=now - timedelta(hours=3),
            ),
            ChallengeParticipant(
                challenge_id=invited_challenge.id,
                user_id=alex.id,
                status="invited",
            ),
        ]
    )

    db.session.flush()
    refresh_challenge_state(active_challenge)
    db.session.commit()
    return True
