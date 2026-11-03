import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app


class AccountRouteTests(unittest.TestCase):
    def test_each_account_action_has_exactly_one_handler(self):
        for path in [
            "/api/account/close-all",
            "/api/account/pause-automation",
            "/api/account/resume-automation",
            "/api/account/emergency-stop",
        ]:
            handlers = [
                r for r in app.routes
                if getattr(r, "path", None) == path and "POST" in getattr(r, "methods", set())
            ]
            self.assertEqual(len(handlers), 1, path)
            self.assertEqual(handlers[0].endpoint.__module__, "app.routers.account_actions", path)


if __name__ == "__main__":
    unittest.main()
