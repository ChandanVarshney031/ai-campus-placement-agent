import uuid
from flask import Blueprint, Response, jsonify, render_template, request, session

from utils.weekly_review_generator import (
    WeeklyReviewError,
    aggregate_weekly_activity,
    export_weekly_review_markdown,
    get_shared_weekly_review,
    list_weekly_reviews,
    save_weekly_review,
)

weekly_review_bp = Blueprint("weekly_review", __name__)


def _resolve_user_id() -> str:
    if session.get("user_id"):
        return str(session["user_id"])
    uid = f"user-{uuid.uuid4().hex[:12]}"
    session["user_id"] = uid
    return uid


@weekly_review_bp.route("/weekly-review", methods=["GET"])
def weekly_review_page():
    user_id = _resolve_user_id()
    activity = aggregate_weekly_activity(user_id)
    reviews = list_weekly_reviews(user_id)
    return render_template("weekly_review.html", activity=activity, reviews=reviews)


@weekly_review_bp.route("/weekly-review/share/<share_token>", methods=["GET"])
def shared_weekly_review(share_token: str):
    try:
        review = get_shared_weekly_review(share_token)
        return jsonify({"success": True, "review": review}), 200
    except WeeklyReviewError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code


@weekly_review_bp.route("/api/weekly-review", methods=["GET", "POST"])
def api_weekly_review():
    user_id = _resolve_user_id()
    if request.method == "GET":
        return jsonify({
            "success": True,
            "activity": aggregate_weekly_activity(user_id),
            "reviews": list_weekly_reviews(user_id),
        }), 200

    payload = request.get_json(silent=True) or {}
    review = save_weekly_review(user_id, payload)
    return jsonify({"success": True, "review": review}), 201


@weekly_review_bp.route("/api/weekly-review/<review_id>/export", methods=["GET"])
def api_export_weekly_review(review_id: str):
    try:
        md = export_weekly_review_markdown(review_id)
        return Response(
            md,
            mimetype="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="weekly_review_{review_id}.md"'
            },
        )
    except WeeklyReviewError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
