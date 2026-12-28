"""Member-only investment learning reports."""
from decimal import Decimal

from flask import Blueprint, jsonify, redirect, render_template, request, url_for

from app.routes.auth import get_current_user
from app.services.learning_report import get_learning_report, resolve_period

reports_bp = Blueprint("reports", __name__)


@reports_bp.after_request
def prevent_private_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@reports_bp.app_template_filter("report_money")
def report_money(value):
    if value is None:
        return "—"
    return format(Decimal(value), ",.2f")


def requested_report(user):
    return get_learning_report(
        user["id"], request.args.get("period","month"),
        request.args.get("start"), request.args.get("end")
    )


@reports_bp.get("/report")
def report_page():
    user = get_current_user()
    if user is None:
        return redirect(url_for("auth.login"))
    try:
        report = requested_report(user)
    except ValueError as exc:
        # Keep the date form usable after invalid user input. No misleading totals.
        return render_template("report.html", report=None, error=str(exc),
                               period=resolve_period()), 400
    return render_template("report.html",report=report,error=None,period=report["period"])


@reports_bp.get("/api/report")
def report_data():
    user = get_current_user()
    if user is None:
        return jsonify(error="請先登入帳號"), 401
    try:
        report = requested_report(user)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(status="ok", data=report)
