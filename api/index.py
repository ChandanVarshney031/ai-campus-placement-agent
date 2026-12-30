"""
Vercel Serverless Function WSGI Entrypoint for AI Campus Placement Agent.
Exports the Flask WSGI callable `app` for Vercel Python runtime execution.
"""

import os
import sys
import traceback
import secrets
from pathlib import Path

# Ensure root directory is on the Python module search path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Ensure VERCEL environment variable is set
os.environ.setdefault("VERCEL", "1")

# Set a default FLASK_SECRET_KEY for Vercel if not set (temporary fix)
# In production, this should be set as an environment variable in Vercel dashboard
if not os.getenv("FLASK_SECRET_KEY"):
    os.environ["FLASK_SECRET_KEY"] = secrets.token_hex(32)
    print("FLASK_SECRET_KEY not set in Vercel environment; using auto-generated key for serverless function.", file=sys.stderr)

# Import the Flask application instance with error handling
try:
    from app import app
except Exception as e:
    # Log the error for debugging
    error_msg = f"Flask app import failed: {str(e)}\n{traceback.format_exc()}"
    print(error_msg, file=sys.stderr)
    # Raise a clear error for Vercel
    raise RuntimeError(f"Flask app initialization failed: {error_msg}") from e

# Vercel Python requires exposing the WSGI app as `app` or `handler`
# The Flask app is already named `app`, so it will be used automatically
__all__ = ["app"]
