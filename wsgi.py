"""
Production WSGI Entrypoint for AI Campus Placement Agent (#DisableDebug).
========================================================================
Exports the Flask application instance `app` configured for production WSGI servers
(Gunicorn, uWSGI, Waitress, etc.).

Strictly enforces debug mode is disabled and fail-closed security in production.
"""

import os

# Ensure production environment variables by default in WSGI entrypoint
os.environ.setdefault("APP_ENV", "production")
os.environ["FLASK_DEBUG"] = "0"

from app import app

# Strictly enforce debug mode is disabled for production WSGI server
app.config["DEBUG"] = False
app.debug = False

# Ensure production cookie hardening flag
if os.getenv("APP_ENV", "").lower() == "production" or os.getenv("FLASK_ENV", "").lower() == "production":
    app.config["ENV"] = "production"

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    host = os.getenv("HOST", "0.0.0.0")
    print(f" * Running production WSGI entrypoint on http://{host}:{port} (Debug: OFF)")
    app.run(host=host, port=port, debug=False)