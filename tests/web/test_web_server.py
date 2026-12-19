"""WEB LAYER, HTTP level: a real server on an ephemeral port.

setUpClass / tearDownClass (JUnit @BeforeAll / @AfterAll) start and stop one
server for the whole class, because starting a socket per test would be slow
(F.I.R.S.T.: Fast). Everything else uses the in-process API tests.
"""
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib import error, request

from scppms.clock import FakeClock
from scppms.web.server import build_api, make_handler


class LiveServerTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):                                              # @BeforeAll
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = str(Path(cls.tmp.name) / "web.db")
        ready = threading.Event()

        def run():
            # SQLite connections belong to one thread: build and close everything in the server thread,
            # exactly as `python -m scppms.web` does in its main thread.
            api, repo = build_api(cls.db, demo=False, clock=FakeClock())
            cls.api = api
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(api))
            httpd.daemon_threads = True
            cls.httpd, cls.base = httpd, f"http://127.0.0.1:{httpd.server_address[1]}"
            ready.set()
            httpd.serve_forever()
            httpd.server_close()
            repo.close()

        cls.thread = threading.Thread(target=run, daemon=True)
        cls.thread.start()
        assert ready.wait(10), "server did not start"

    @classmethod
    def tearDownClass(cls):                                           # @AfterAll
        cls.httpd.shutdown()
        cls.thread.join(5)
        cls.tmp.cleanup()

    def fetch(self, path, method="GET", body=None, token=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = request.Request(self.base + path, data=data, method=method)
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with request.urlopen(req) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def login(self, uid):
        status, _, body = self.fetch("/api/login", "POST", {"user_id": uid, "password": uid})
        self.assertEqual(200, status)
        return json.loads(body)["token"]

    # ---- static files
    def test_index_is_served_with_security_headers(self):
        status, headers, body = self.fetch("/")
        self.assertEqual(200, status)
        self.assertIn(b"ParkNova", body)
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual("nosniff", headers["X-Content-Type-Options"])

    def test_the_static_files_have_the_right_content_types(self):
        for path, ctype in (("/app.js", "text/javascript"), ("/qr.js", "text/javascript"), ("/style.css", "text/css"),
                            ("/img/auth-bg.jpg", "image/jpeg"), ("/img/logo-chrome.png", "image/png"),
                            ("/logo.svg", "image/svg+xml")):
            with self.subTest(path=path):
                status, headers, _ = self.fetch(path)
                self.assertEqual(200, status)
                self.assertTrue(headers["Content-Type"].startswith(ctype))

    def test_only_whitelisted_files_are_served(self):
        for path in ("/../scppms/app.py", "/..%2fscppms%2fapp.py", "/api.py", "/scppms.db", "/static/app.js"):
            with self.subTest(path=path):
                self.assertEqual(404, self.fetch(path)[0])

    def test_favicon_is_empty_not_a_404(self):
        self.assertEqual(204, self.fetch("/favicon.ico")[0])

    # ---- API over HTTP
    def test_login_and_dashboard_round_trip(self):
        token = self.login("S001")
        status, headers, body = self.fetch("/api/dashboard", token=token)
        self.assertEqual(200, status)
        self.assertTrue(headers["Content-Type"].startswith("application/json"))
        self.assertEqual("CAI1234", json.loads(body)["vehicle"]["plate"])

    def test_missing_token_is_401_json(self):
        status, _, body = self.fetch("/api/dashboard")
        self.assertEqual(401, status)
        self.assertIn("error", json.loads(body))

    def test_malformed_json_is_400_not_a_crash(self):
        status, _, body = self.fetch("/api/login", "POST", raw=b"{not json")
        self.assertEqual(400, status)
        self.assertIn("valid JSON", json.loads(body)["error"])

    def test_json_body_must_be_an_object(self):
        self.assertEqual(400, self.fetch("/api/login", "POST", raw=b"[1,2]")[0])

    def test_oversized_body_is_413(self):
        self.assertEqual(413, self.fetch("/api/login", "POST", raw=b" " * (70 * 1024))[0])

    def test_an_unexpected_bug_becomes_a_json_500_not_a_dropped_connection(self):
        with patch.object(self.api, "handle", side_effect=RuntimeError("boom")), \
                patch("scppms.web.server.traceback.print_exc"):
            status, _, body = self.fetch("/api/occupancy")
        self.assertEqual(500, status)
        self.assertNotIn("boom", body.decode())                      # internal details are not leaked

    def test_pdf_download_has_attachment_headers(self):
        token = self.login("A001")
        status, headers, body = self.fetch("/api/reports/occupancy?format=pdf", token=token)
        self.assertEqual(200, status)
        self.assertEqual('attachment; filename="occupancy-report.pdf"', headers["Content-Disposition"])
        self.assertTrue(body.startswith(b"%PDF"))

    def test_data_survives_a_restart_of_the_api(self):
        """Persistence is shared with the CLI: a POST must reach the SQLite file."""
        token = self.login("S003")
        self.assertEqual(201, self.fetch("/api/vehicle", "POST", {"plate": "SAVED1"}, token)[0])
        from scppms.persistence import SqliteRepository
        reloaded = SqliteRepository(self.db)
        try:
            self.assertIsNotNone(reloaded.load().get_vehicle("SAVED1"))
        finally:
            reloaded.close()


if __name__ == "__main__":
    unittest.main()
