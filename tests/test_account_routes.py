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

    def test_each_paper_action_has_exactly_one_handler(self):
        for path in [
            "/api/paper/pause",
            "/api/paper/resume",
            "/api/paper/emergency-stop",
            "/api/paper/close-all",
            "/api/paper/backtest",
            "/api/paper/source",
        ]:
            handlers = [
                r for r in app.routes
                if getattr(r, "path", None) == path and "POST" in getattr(r, "methods", set())
            ]
            self.assertEqual(len(handlers), 1, path)
            self.assertEqual(handlers[0].endpoint.__module__, "app.routers.paper_trading", path)

        delete_source = [
            r for r in app.routes
            if getattr(r, "path", None) == "/api/paper/source" and "DELETE" in getattr(r, "methods", set())
        ]
        self.assertEqual(len(delete_source), 1)


if __name__ == "__main__":
    unittest.main()
