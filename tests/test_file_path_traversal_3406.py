"""
Path Traversal & File Containment Security Tests (#3406).
=========================================================
Verifies:
1. Shared path utilities (`utils/safe_temp_upload.py`) reject `../`, absolute paths,
   Windows separators, null bytes, symlinks, and single/double URL-encoded variants.
2. Sandbox helper (`utils/upload_security_sandbox.py:process_in_temp_dir`) replaces
   user filenames with generated UUID names inside its temp directory.
3. Cache & route handlers reject traversal payloads across endpoints when Flask is available.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from utils.safe_temp_upload import (
    UnsafeUploadPathError,
    resolve_safe_path_in_directory,
    resolve_safe_upload_path,
    sanitize_download_filename,
    validate_safe_identifier,
)
from utils.upload_security_sandbox import process_in_temp_dir

REPO_ROOT = Path(__file__).resolve().parents[1]
HAS_FLASK = importlib.util.find_spec("flask") is not None

TRAVERSAL_PAYLOADS = (
    "../secret.pdf",
    "../../etc/passwd",
    "..\\..\\Windows\\win.ini",
    "/etc/passwd",
    "C:\\Windows\\System32\\cmd.exe",
    "%2e%2e%2fsecret.pdf",
    "%2e%2e/%2e%2e/etc/passwd",
    "%252e%252e%252fsecret.pdf",
    "valid/../../escape",
    "id\x00.pdf",
    "..",
    ".hidden",
)


class TestSafePathHelpersUnit3406(unittest.TestCase):
    """Unit tests verifying allowlist, identifier generation, and containment checks."""

    def test_validate_safe_identifier_blocks_all_traversal_variants(self):
        for payload in TRAVERSAL_PAYLOADS:
            with self.subTest(payload=payload):
                with self.assertRaises(UnsafeUploadPathError):
                    validate_safe_identifier(payload, "test_id")

        self.assertEqual(validate_safe_identifier("abc-123_XYZ"), "abc-123_XYZ")

    def test_resolve_safe_path_in_directory_blocks_escapes_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = os.path.join(tmpdir, "reports")
            outside = os.path.join(tmpdir, "secret.txt")
            os.makedirs(base, exist_ok=True)
            with open(outside, "w", encoding="utf-8") as fh:
                fh.write("top-secret")

            for payload in TRAVERSAL_PAYLOADS:
                with self.subTest(payload=payload):
                    with self.assertRaises(UnsafeUploadPathError):
                        resolve_safe_path_in_directory(base, payload)

            # Symlink pointing outside base directory must also be rejected
            link_path = os.path.join(base, "symlink_report.pdf")
            try:
                os.symlink(outside, link_path)
            except (OSError, NotImplementedError):
                link_path = None

            if link_path:
                with self.assertRaises(UnsafeUploadPathError):
                    resolve_safe_path_in_directory(base, "symlink_report.pdf")

            safe_target = resolve_safe_path_in_directory(base, "report_123.pdf")
            self.assertEqual(
                os.path.commonpath([os.path.realpath(base), safe_target]),
                os.path.realpath(base),
            )

    def test_resolve_safe_upload_path_replaces_user_filename_with_generated_id(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            generated = resolve_safe_upload_path(tmpdir, "../../evil\\../resume.pdf")
            self.assertEqual(os.path.dirname(generated), os.path.realpath(tmpdir))
            self.assertTrue(os.path.basename(generated).startswith("upload_"))
            self.assertTrue(generated.endswith(".pdf"))
            self.assertNotIn("evil", os.path.basename(generated))

            with self.assertRaises(UnsafeUploadPathError):
                resolve_safe_upload_path(tmpdir, "../../script.sh")

    def test_process_in_temp_dir_replaces_traversal_name_with_generated_uuid_name(self):
        seen_paths = []

        def _capture(path_obj: Path) -> str:
            seen_paths.append(path_obj)
            return path_obj.read_text(encoding="utf-8")

        result = process_in_temp_dir(b"hello", "../../etc/passwd.txt", _capture)
        self.assertEqual(result, "hello")
        self.assertEqual(len(seen_paths), 1)
        self.assertTrue(seen_paths[0].name.startswith("upload_"))
        self.assertFalse(seen_paths[0].exists())

    def test_sanitize_download_filename_uses_allowlist(self):
        self.assertEqual(
            sanitize_download_filename("../../%2e%2e/etc/my report?.pdf"),
            "my_report.pdf",
        )
        self.assertEqual(sanitize_download_filename("", default="fallback.pdf"), "fallback.pdf")

    def test_audit_documentation_lists_send_file_and_write_callsites(self):
        audit_doc = (REPO_ROOT / "docs" / "FILE_PATH_AUDIT.md").read_text(encoding="utf-8")
        for expected in ("send_file", "send_from_directory", "routes/reports.py", "routes/common.py", "routes/pwa.py"):
            self.assertIn(expected, audit_doc)


@unittest.skipUnless(HAS_FLASK, "Flask runtime is required for HTTP path traversal tests")
class TestFlaskEndpointsTraversal3406(unittest.TestCase):
    """Integration tests probing file upload and download endpoints with traversal payloads."""

    @classmethod
    def setUpClass(cls):
        import config
        from routes import create_app

        cls._tmp_dir = tempfile.TemporaryDirectory()
        cls._orig_db = config.DATABASE_PATH
        cls._orig_upload = config.UPLOAD_FOLDER
        cls._orig_report = config.REPORT_FOLDER
        config.DATABASE_PATH = os.path.join(cls._tmp_dir.name, "test_paths.db")
        config.UPLOAD_FOLDER = os.path.join(cls._tmp_dir.name, "uploads")
        config.REPORT_FOLDER = os.path.join(cls._tmp_dir.name, "reports")
        os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
        os.makedirs(config.REPORT_FOLDER, exist_ok=True)

        cls.app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        import config

        config.DATABASE_PATH = cls._orig_db
        config.UPLOAD_FOLDER = cls._orig_upload
        config.REPORT_FOLDER = cls._orig_report
        cls._tmp_dir.cleanup()

    def test_traversal_strings_rejected_across_report_and_resume_endpoints(self):
        from routes.common import get_resume_review_cache, save_resume_review_cache

        for payload in ("../secret", "%2e%2e%2fsecret", "..\\evil", "/etc/passwd"):
            with self.subTest(payload=payload):
                with self.assertRaises(UnsafeUploadPathError):
                    save_resume_review_cache(payload, {"ok": True})
                with self.assertRaises(UnsafeUploadPathError):
                    get_resume_review_cache(payload)

        endpoints = [
            "/resume/review/{payload}",
            "/resume/templates/{payload}",
            "/resume/download/{payload}",
            "/certificate/{payload}/download",
            "/download/{payload}",
            "/download/skills-gap/{payload}",
            "/api/analysis/{payload}/download-clean-resume",
            "/download/interview-transcript/{payload}",
            "/download/preparation-summary/{payload}",
            "/company/Google/cheat-sheet?student_id={payload}",
            "/resume/templates?file_uuid={payload}",
        ]
        url_variants = [
            "../../etc/passwd",
            "%2e%2e%2f%2e%2e%2fetc%2fpasswd",
            "%252e%252e%252fsecret",
            "..\\..\\secret",
        ]
        for tpl in endpoints:
            for variant in url_variants:
                url = tpl.replace("{payload}", variant)
                resp = self.client.get(url)
                self.assertIn(
                    resp.status_code,
                    (400, 403, 404),
                    f"Unexpected status {resp.status_code} for traversal probe {url}",
                )

        # POST /resume/download with traversal file_uuid must return 400
        post_dl = self.client.post("/resume/download", data={"file_uuid": "../secret"})
        self.assertEqual(post_dl.status_code, 400)


if __name__ == "__main__":
    unittest.main()
