"""Public routes (landing page and health check)."""

from flask import Blueprint, g, jsonify, redirect, render_template, url_for

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def landing():
    """Public landing page for StudyPilot."""
    if g.current_user is not None:
        return redirect(url_for("dashboard.index"))
    return render_template("landing.html")


@main_bp.route("/health")
def health():
    """Simple health check endpoint for deployments."""
    return jsonify({"status": "ok", "app": "StudyPilot"}), 200
