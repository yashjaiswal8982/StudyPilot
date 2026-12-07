"""Tests for Render Blueprint deployment configuration, DB persistence, and WSGI entry point."""

from pathlib import Path

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from config import normalize_database_url
from studypilot import create_app
from studypilot.extensions import db
from studypilot.models import Achievement, Mission, Streak, User, UserProgress


def test_render_yaml_blueprint_configuration():
    """Verify render.yaml exists and defines the required Render service and database."""
    render_file = Path(__file__).resolve().parent.parent / "render.yaml"
    assert render_file.is_file()
    content = render_file.read_text(encoding="utf-8")

    assert "name: studypilot-db" in content
    assert "name: studypilot" in content
    assert "type: web" in content
    assert "runtime: python" in content
    assert "buildCommand: pip install -r requirements.txt" in content
    assert "startCommand: gunicorn --bind 0.0.0.0:$PORT app:app" in content
    assert "healthCheckPath: /health" in content
    assert "key: SECRET_KEY" in content
    assert "generateValue: true" in content
    assert "key: DATABASE_URL" in content
    assert "property: connectionString" in content


def test_requirements_contains_gunicorn_and_psycopg():
    """Verify requirements.txt includes gunicorn and psycopg[binary] without Python 3.13-only gate."""
    req_file = Path(__file__).resolve().parent.parent / "requirements.txt"
    content = req_file.read_text(encoding="utf-8")
    assert "gunicorn==" in content
    assert "psycopg[binary]==" in content
    assert "; python_version" not in content


def test_database_url_normalization():
    """Verify SQLite default and Render/Heroku PostgreSQL URL normalization."""
    sqlite_url = normalize_database_url(None)
    assert sqlite_url.startswith("sqlite:///")
    assert sqlite_url.endswith("instance/studypilot.db")

    assert (
        normalize_database_url("postgres://user:pass@host:5432/dbname")
        == "postgresql+psycopg://user:pass@host:5432/dbname"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host:5432/dbname")
        == "postgresql+psycopg://user:pass@host:5432/dbname"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@host:5432/dbname")
        == "postgresql+psycopg://user:pass@host:5432/dbname"
    )


def test_wsgi_entry_point_exposes_flask_app():
    """Verify app.py exposes a valid Flask WSGI application named app."""
    import app as entry_module

    assert isinstance(entry_module.app, Flask)
    client = entry_module.app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"


def test_production_config_uses_env_and_proxy_fix(monkeypatch, tmp_path):
    """Verify production app reads SECRET_KEY and DATABASE_URL from env and enables ProxyFix."""
    db_path = tmp_path / "prod_sim.db"
    monkeypatch.setenv("SECRET_KEY", "test-production-secret-123")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")

    prod_app = create_app("production")
    assert prod_app.config["SECRET_KEY"] == "test-production-secret-123"
    assert prod_app.config["SQLALCHEMY_DATABASE_URI"] == f"sqlite:///{db_path.as_posix()}"
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    assert isinstance(prod_app.wsgi_app, ProxyFix)

    with prod_app.app_context():
        db.engine.dispose()


def test_database_initialization_preserves_existing_data_across_restarts(monkeypatch, tmp_path):
    """Restarting create_app() against an existing database must never erase existing data."""
    db_path = tmp_path / "persistent_restart.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")

    # First application startup: create user & mission
    app1 = create_app("development")
    with app1.app_context():
        user = User(full_name="Persist User", username="persist_u", email="persist@example.edu")
        user.set_password("StrongPass123!")
        db.session.add(user)
        db.session.flush()
        db.session.add(UserProgress(user_id=user.id, total_xp=75, current_level=1))
        db.session.add(Streak(user_id=user.id, current_streak=2, longest_streak=2))
        db.session.add(Mission(user_id=user.id, title="Survive Restart", difficulty="Medium", xp_reward=25))
        db.session.commit()
        db.engine.dispose()

    # Second application startup (simulating Render restart / redeploy)
    app2 = create_app("development")
    with app2.app_context():
        persisted_user = User.query.filter_by(username="persist_u").first()
        assert persisted_user is not None
        assert persisted_user.progress.total_xp == 75
        assert persisted_user.streak.current_streak == 2
        assert Mission.query.filter_by(user_id=persisted_user.id, title="Survive Restart").count() == 1
        assert Achievement.query.count() == 6
        db.engine.dispose()
