from flask import Blueprint, jsonify, render_template

from utils.devtools_lab import DEVTOOLS_EXERCISES

devtools_lab_bp = Blueprint("devtools_lab", __name__)


@devtools_lab_bp.route("/devtools-debugging-lab", methods=["GET"])
def devtools_lab_page():
    return render_template("devtools_debugging_lab.html", exercises=DEVTOOLS_EXERCISES)


@devtools_lab_bp.route("/api/devtools-lab/exercises", methods=["GET"])
def api_devtools_exercises():
    return jsonify({"success": True, "exercises": DEVTOOLS_EXERCISES}), 200
