from flask import Blueprint, jsonify, render_template, request

from utils.sql_query_builder import SQL_EXERCISES, SQLBuilderError, verify_sql_query

sql_builder_bp = Blueprint("sql_builder", __name__)


@sql_builder_bp.route("/sql-query-builder", methods=["GET"])
def sql_builder_page():
    return render_template("sql_query_builder.html", exercises=SQL_EXERCISES)


@sql_builder_bp.route("/api/sql-builder/verify", methods=["POST"])
def api_verify_sql():
    payload = request.get_json(silent=True) or {}
    exercise_id = str(payload.get("exercise_id") or "").strip()
    user_sql = str(payload.get("sql") or "")
    try:
        result = verify_sql_query(exercise_id, user_sql)
        return jsonify({"success": True, "result": result}), 200
    except SQLBuilderError as exc:
        return jsonify({"success": False, "message": exc.message}), exc.status_code
