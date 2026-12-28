import os
import hmac

from flask import request, redirect, url_for, session
from app.routes.auth import get_current_user, get_csrf_token
from app.routes.agent import agent_bp
from flask import Flask, render_template, jsonify
from dotenv import load_dotenv
from app.routes.market import market_bp
from app.routes.tools import tools_bp
from app.journal_db import init_app as init_journal_db
from app.routes.journal import journal_bp
from app.routes.auth import auth_bp
from app.routes.radar import radar_bp
from app.routes.reports import reports_bp

def create_app(test_config=None):
    load_dotenv()

    app = Flask(__name__)
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["TOOL_API_KEY"] = os.getenv("TOOL_API_KEY")
    app.config["AGENT_WEBHOOK_KEY"] = os.getenv("AGENT_WEBHOOK_KEY")
    app.config["AGENT_WEBHOOK_URL"] = os.getenv("AGENT_WEBHOOK_URL") or "http://127.0.0.1:5678/webhook/stocklens-agent"

    app.config["JOURNAL_DATABASE"] = os.path.join(
        app.instance_path,
        "stocklens_journal.sqlite3"
    )

    if test_config is not None:
        app.config.update(test_config)

    init_journal_db(app)
    app.register_blueprint(tools_bp)
    app.register_blueprint(agent_bp)
    app.register_blueprint(market_bp)
    app.register_blueprint(journal_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(radar_bp)
    app.register_blueprint(reports_bp)
    
    protected_endpoints = {
        "index",
        "agent_page",
        "market.market_page",
        "agent.chat"
    }

    @app.before_request
    def require_member_login():
        if request.endpoint not in protected_endpoints:
            return None

        if get_current_user() is None:
            if request.endpoint == "agent.chat":
                return jsonify({
                    "status": "error",
                    "message": "請先登入帳號"
                }), 401

            return redirect(url_for("auth.login"))

        if request.endpoint == "agent.chat":
            expected = session.get("_csrf_token", "")
            supplied = request.headers.get("X-CSRF-Token", "")

            if not expected or not hmac.compare_digest(
                expected.encode(), supplied.encode()
            ):
                return jsonify({
                    "status": "error",
                    "message": "請重新整理頁面後再試"
                }), 403

    @app.context_processor
    def inject_member_context():
        user = get_current_user()

        return {
            "current_user": user,
            "csrf_token": get_csrf_token() if user else None
        }

    @app.after_request
    def prevent_member_cache(response):
        if request.endpoint in protected_endpoints:
            response.headers["Cache-Control"] = "no-store"

        return response

    @app.get("/")
    def index():
        return render_template("index.html")
    
    @app.get("/agent")
    def agent_page():
        return render_template("agent.html")

    @app.get("/api/health")
    def health():
        return jsonify({
            "status": "ok",
            "service": "StockLens AI"
        })

    return app