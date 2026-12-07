"""SQLAlchemy database models for StudyPilot."""

from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from studypilot.extensions import db


def utc_now() -> datetime:
    """Return current UTC timestamp without tzinfo for consistent SQLite/PostgreSQL storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    """Registered student account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    bio = db.Column(db.String(255), nullable=False, default="")
    avatar_color = db.Column(db.String(20), nullable=False, default="#6366f1")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    # Relationships
    progress = db.relationship(
        "UserProgress",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    streak = db.relationship(
        "Streak",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    missions = db.relationship(
        "Mission",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="Mission.created_at.desc()",
    )
    xp_transactions = db.relationship(
        "XPTransaction",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="XPTransaction.created_at.desc()",
    )
    user_achievements = db.relationship(
        "UserAchievement",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="UserAchievement.unlocked_at.desc()",
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    @property
    def initials(self) -> str:
        parts = [part for part in self.full_name.strip().split() if part]
        if not parts:
            return self.username[:2].upper()
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    def __repr__(self) -> str:
        return f"<User {self.username}>"


class Mission(db.Model):
    """Academic task / mission created by a student."""

    __tablename__ = "missions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    category = db.Column(db.String(50), nullable=False, default="Study")
    difficulty = db.Column(db.String(20), nullable=False, default="Easy")
    xp_reward = db.Column(db.Integer, nullable=False, default=10)
    deadline = db.Column(db.DateTime, nullable=True, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    xp_awarded = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    user = db.relationship("User", back_populates="missions")

    def __repr__(self) -> str:
        return f"<Mission {self.id} {self.title!r} ({self.status})>"


class XPTransaction(db.Model):
    """Immutable ledger of XP earned by a student."""

    __tablename__ = "xp_transactions"
    __table_args__ = (
        db.UniqueConstraint("user_id", "reference_key", name="uq_xp_tx_user_reference"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount = db.Column(db.Integer, nullable=False)
    source_type = db.Column(db.String(40), nullable=False, index=True)
    source_id = db.Column(db.Integer, nullable=True)
    reference_key = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)

    user = db.relationship("User", back_populates="xp_transactions")

    def __repr__(self) -> str:
        return f"<XPTransaction user={self.user_id} +{self.amount} {self.source_type}>"


class UserProgress(db.Model):
    """Cached XP, level, and completed-mission summary per student."""

    __tablename__ = "user_progress"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    total_xp = db.Column(db.Integer, nullable=False, default=0)
    current_level = db.Column(db.Integer, nullable=False, default=1)
    completed_missions_count = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    user = db.relationship("User", back_populates="progress")

    def __repr__(self) -> str:
        return f"<UserProgress user={self.user_id} L{self.current_level} ({self.total_xp} XP)>"


class Streak(db.Model):
    """Daily streak tracking per student."""

    __tablename__ = "streaks"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    current_streak = db.Column(db.Integer, nullable=False, default=0)
    longest_streak = db.Column(db.Integer, nullable=False, default=0)
    last_activity_date = db.Column(db.Date, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    user = db.relationship("User", back_populates="streak")

    def __repr__(self) -> str:
        return f"<Streak user={self.user_id} current={self.current_streak} longest={self.longest_streak}>"


class Achievement(db.Model):
    """Master catalog of unlockable achievements."""

    __tablename__ = "achievements"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255), nullable=False)
    unlock_condition = db.Column(db.String(255), nullable=False)
    icon = db.Column(db.String(50), nullable=False, default="trophy")
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    user_achievements = db.relationship(
        "UserAchievement",
        back_populates="achievement",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Achievement {self.code}>"


class UserAchievement(db.Model):
    """Achievements unlocked by individual students."""

    __tablename__ = "user_achievements"
    __table_args__ = (
        db.UniqueConstraint("user_id", "achievement_id", name="uq_user_achievement"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    achievement_id = db.Column(
        db.Integer,
        db.ForeignKey("achievements.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    unlocked_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="user_achievements")
    achievement = db.relationship("Achievement", back_populates="user_achievements")

    def __repr__(self) -> str:
        return f"<UserAchievement user={self.user_id} achievement={self.achievement_id}>"


class Friendship(db.Model):
    """Friend requests and accepted friendships between students."""

    __tablename__ = "friendships"
    __table_args__ = (
        db.UniqueConstraint("requester_id", "addressee_id", name="uq_friendship_pair"),
        db.CheckConstraint("requester_id != addressee_id", name="ck_no_self_friendship"),
    )

    id = db.Column(db.Integer, primary_key=True)
    requester_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    addressee_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    responded_at = db.Column(db.DateTime, nullable=True)

    requester = db.relationship("User", foreign_keys=[requester_id])
    addressee = db.relationship("User", foreign_keys=[addressee_id])

    def __repr__(self) -> str:
        return f"<Friendship {self.requester_id}->{self.addressee_id} ({self.status})>"


class Challenge(db.Model):
    """Competitive challenge between friends."""

    __tablename__ = "challenges"

    id = db.Column(db.Integer, primary_key=True)
    creator_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    challenge_type = db.Column(db.String(50), nullable=False)
    goal_target = db.Column(db.Integer, nullable=True)
    metric = db.Column(db.String(20), nullable=False)  # 'missions' or 'xp'
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    winner_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reward_xp = db.Column(db.Integer, nullable=False, default=30)
    reward_distributed = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    creator = db.relationship("User", foreign_keys=[creator_id])
    winner = db.relationship("User", foreign_keys=[winner_id])
    participants = db.relationship(
        "ChallengeParticipant",
        back_populates="challenge",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Challenge {self.id} {self.title!r} ({self.status})>"


class ChallengeParticipant(db.Model):
    """Participation record and progress in a friend challenge."""

    __tablename__ = "challenge_participants"
    __table_args__ = (
        db.UniqueConstraint("challenge_id", "user_id", name="uq_challenge_participant"),
    )

    id = db.Column(db.Integer, primary_key=True)
    challenge_id = db.Column(
        db.Integer,
        db.ForeignKey("challenges.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = db.Column(db.String(20), nullable=False, default="invited", index=True)
    progress_value = db.Column(db.Integer, nullable=False, default=0)
    joined_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    challenge = db.relationship("Challenge", back_populates="participants")
    user = db.relationship("User")

    def __repr__(self) -> str:
        return f"<ChallengeParticipant c={self.challenge_id} u={self.user_id} ({self.status})>"
