"""Tools Directory Blueprint (#3407).

Serves the searchable, category-filterable Tools page (`/tools`) and matching
JSON endpoint (`/api/tools`) backed exclusively by `utils/tools_registry.py`.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from utils.tools_registry import filter_tools, get_all_tools, get_tool_categories

tools_directory_bp = Blueprint("tools_directory", __name__)


@tools_directory_bp.route("/tools", methods=["GET"])
def tools_directory_page():
    """Render the searchable, keyboard-accessible Tools directory page."""
    query = str(request.args.get("q") or "").strip()
    active_category = str(request.args.get("category") or "All").strip() or "All"
    categories = get_tool_categories()
    all_tools = get_all_tools()
    filtered_tools = filter_tools(query=query, category=active_category)
    return render_template(
        "tools_directory.html",
        tools=filtered_tools,
        categories=categories,
        total_tools=len(all_tools),
        filtered_count=len(filtered_tools),
        query=query,
        active_category=active_category,
    )


@tools_directory_bp.route("/api/tools", methods=["GET"])
def api_tools_directory():
    """Return tools from the single unified registry with optional search/category filters."""
    query = str(request.args.get("q") or "").strip()
    category = str(request.args.get("category") or "All").strip() or "All"
    all_tools = get_all_tools()
    filtered_tools = filter_tools(query=query, category=category)
    return jsonify(
        {
            "success": True,
            "tools": filtered_tools,
            "categories": get_tool_categories(),
            "total_count": len(all_tools),
            "filtered_count": len(filtered_tools),
        }
    ), 200
