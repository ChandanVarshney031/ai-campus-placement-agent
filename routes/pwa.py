"""
Root-level routes for the Progressive Web App files (#471, #931).

The manifest, service worker and offline page have to be reachable at the site
root, without a login redirect: browsers refuse to register a service worker
whose script request is redirected.
"""

from flask import Blueprint, Response, current_app, render_template, request
from utils.safe_temp_upload import safe_send_from_directory_allowlisted
from utils.security_txt import get_disclosure_policy_context, render_security_txt
from utils.seo_service import build_robots_txt, build_sitemap_xml, normalize_base_url

pwa_bp = Blueprint("pwa", __name__)

_STATIC_PWA_ALLOWLIST = frozenset({"manifest.json", "sw.js"})

# Endpoint names that the login guard must never redirect.
PWA_ENDPOINTS = frozenset({
    "manifest",
    "service_worker",
    "offline",
    "robots_txt",
    "sitemap_xml",
    "security_txt",
})


def _send_static_file(filename: str, mimetype: str):
    return safe_send_from_directory_allowlisted(
        current_app.static_folder,
        filename,
        _STATIC_PWA_ALLOWLIST,
        mimetype=mimetype,
    )


@pwa_bp.route("/manifest.json", methods=["GET"])
def manifest():
    """Serve the Web App Manifest for PWA installability."""
    return _send_static_file("manifest.json", "application/manifest+json")


@pwa_bp.route("/sw.js", methods=["GET"])
def service_worker():
    """Serve the service worker script with root scope permission."""
    response = _send_static_file("sw.js", "application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@pwa_bp.route("/offline", methods=["GET"])
def offline():
    """Serve the fallback page shown while disconnected."""
    return render_template("offline.html")


def _resolve_request_base_url() -> str:
    configured = current_app.config.get("APP_BASE_URL") or current_app.config.get("BASE_URL")
    if request and request.host_url:
        host_url = request.host_url.rstrip("/")
        # Prefer the incoming request host/scheme unless it lacks a host.
        if host_url:
            return normalize_base_url(host_url)
    return normalize_base_url(configured)


@pwa_bp.route("/robots.txt", methods=["GET"])
def robots_txt():
    """Serve crawl directives disallowing private/API routes and advertising /sitemap.xml."""
    content = build_robots_txt(_resolve_request_base_url())
    return Response(content, status=200, mimetype="text/plain; charset=utf-8")


@pwa_bp.route("/sitemap.xml", methods=["GET"])
def sitemap_xml():
    """Serve the XML sitemap listing only public, non-authenticated pages."""
    content = build_sitemap_xml(_resolve_request_base_url())
    return Response(content, status=200, mimetype="application/xml; charset=utf-8")


@pwa_bp.route("/security", methods=["GET"])
def security_policy():
    """Render the public vulnerability disclosure policy."""
    context = get_disclosure_policy_context(
        app_config=current_app.config,
    )
    return render_template("security_policy.html", **context)


@pwa_bp.route("/.well-known/security.txt", methods=["GET"])
def security_txt():
    """Serve the machine-readable vulnerability disclosure policy."""
    content = render_security_txt(
        app_config=current_app.config,
    )
    return Response(content, status=200, mimetype="text/plain")
