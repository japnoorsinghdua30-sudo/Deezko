import sqlite3
import tempfile
import unittest
from pathlib import Path

from queueless import create_app
from queueless.db import get_db


class ArchitectureTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.database = Path(temporary_directory.name) / "queueless.sqlite3"
        self.app = create_app({"TESTING": True, "DATABASE": self.database})
        self.client = self.app.test_client()

    def initialize_database(self, *options):
        result = self.app.test_cli_runner().invoke(args=["init-db", *options])
        self.assertEqual(result.exit_code, 0, result.exception or result.output)

    def test_flask_shell_and_health_route(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'data-venues-url="/api/v1/venues"', page.data)
        self.assertIn(b'/static/vendor/chart.js-4.5.1.min.js', page.data)

        for path in (
            "/static/css/base.css",
            "/static/js/home.js",
            "/static/vendor/chart.js-4.5.1.min.js",
            "/static/vendor/inter-latin.woff2",
        ):
            with self.client.get(path) as asset:
                self.assertEqual(asset.status_code, 200)

        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok"})
        self.assertFalse(self.database.exists())

    def test_venue_catalog_and_uninitialized_response(self):
        with self.assertLogs(self.app.logger, level="ERROR"):
            response = self.client.get("/api/v1/venues")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["error"]["code"], "venue_catalog_unavailable")
        self.assertFalse(self.database.exists())

        self.initialize_database("--no-demo")
        response = self.client.get("/api/v1/venues")
        self.assertEqual(response.status_code, 200)
        expected_venues = [
            ("brew-bakes", "Brew Bakes"),
            ("canteen", "Canteen"),
            ("college-mess", "College Mess"),
            ("library", "Library"),
            ("sports-block", "Sports Block"),
        ]
        self.assertEqual(
            response.json["venues"],
            [
                {
                    "id": slug,
                    "name": name,
                    "capacity": None,
                    "service_rate_per_minute": None,
                }
                for slug, name in expected_venues
            ],
        )

    def test_reinitialization_preserves_data_and_enforces_foreign_keys(self):
        self.initialize_database()
        with self.app.app_context():
            connection = get_db()
            with connection:
                connection.execute(
                    "UPDATE venues SET capacity = 120 WHERE slug = 'college-mess'"
                )
                venue_id = connection.execute(
                    "SELECT id FROM venues WHERE slug = 'college-mess'"
                ).fetchone()["id"]
                connection.execute(
                    "INSERT INTO occupancy_samples VALUES (?, ?, ?)",
                    (venue_id, "2026-12-09T07:00:00Z", 72),
                )

        self.initialize_database()
        with self.app.app_context():
            connection = get_db()
            count = connection.execute("SELECT count(*) FROM venues").fetchone()[0]
            self.assertEqual(count, 5)
            capacity = connection.execute(
                "SELECT capacity FROM venues WHERE slug = 'college-mess'"
            ).fetchone()["capacity"]
            self.assertEqual(capacity, 120)
            sample = connection.execute(
                "SELECT people_count FROM occupancy_samples"
            ).fetchone()
            self.assertEqual(sample["people_count"], 72)
            with self.assertRaises(sqlite3.IntegrityError), connection:
                connection.execute(
                    "INSERT INTO check_ins (venue_id, crowd_level, reported_at) VALUES (?, ?, ?)",
                    (999, "busy", "2026-12-09T07:00:00Z"),
                )


if __name__ == "__main__":
    unittest.main()
