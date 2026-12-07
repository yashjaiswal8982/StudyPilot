"""Application factory and core Flask setup for StudyPilot."""

import os

import click
from dotenv import load_dotenv
from flask import Flask, g, render_template, session
from werkzeug.middleware.proxy_fix import ProxyFix

from config import CONFIG_MAP, normalize_database_url
from studypilot.extensions import csrf, db
from studypilot.models import User
from studypilot.routes.achievements import achievements_bp
from studypilot.routes.auth import auth_bp
from studypilot.routes.dashboard import dashboard_bp
from studypilot.routes.main import main_bp
from studypilot.routes.missions import missions_bp
from studypilot.routes.profile import profile_bp
from studypilot.routes.social import social_bp
from studypilot.services.seed import seed_achievements, seed_demo_data


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure the Flask application instance."""
    load_dotenv()

    if config_name is None:
        config_name = os.environ.get("FLASK_ENV", "development").lower()
    config_cls = CONFIG_MAP.get(config_name, CONFIG_MAP["development"])

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(config_cls)

    if config_name != "testing":
        app.config["SQLALCHEMY_DATABASE_URI"] = normalize_database_url(
            os.environ.get("DATABASE_URL")
        )
        if os.environ.get("SECRET_KEY"):
            app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]

    if config_name == "production":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Initialize extensions
    db.init_app(app)
    csrf.init_app(app)

    # Register blueprints
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(missions_bp)
    app.register_blueprint(achievements_bp)
    app.register_blueprint(social_bp)
    app.register_blueprint(profile_bp)

    @app.before_request
    def load_logged_in_user() -> None:
        user_id = session.get("user_id")
        if user_id is None:
            g.current_user = None
        else:
            g.current_user = db.session.get(User, user_id)
            if g.current_user is None:
                session.clear()

    @app.context_processor
    def inject_template_globals() -> dict:
        return {
            "current_user": g.get("current_user"),
            "app_name": "StudyPilot",
            "app_tagline": "Show up. Grind daily. Level up.",
        }

    # Error handlers
    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def page_not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    # Ensure tables and master achievement catalog exist (idempotent; never drops data)
    with app.app_context():
        db.create_all()
        seed_achievements()

    # CLI commands
    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Create database tables and seed initial achievements."""
        db.create_all()
        seed_achievements()
        click.echo("Initialized the StudyPilot database and achievements catalog.")

    @app.cli.command("seed-demo")
    def seed_demo_command() -> None:
        """Insert fictional demo users, missions, friends, and challenges (idempotent)."""
        created = seed_demo_data()
        if created:
            click.echo("Seeded StudyPilot demo accounts and sample data.")
        else:
            click.echo("Demo data already exists; no duplicate records inserted.")

    return app
