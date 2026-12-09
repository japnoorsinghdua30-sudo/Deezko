"""Exercise the assembled application with the actual core services and SQLite."""

import tempfile
import unittest
from pathlib import Path

from queueless import create_app, db
from queueless.services.timing import parse_time


def campus(hour):
    return f"2026-12-09T{hour}:00+05:30"


VISIT = {"earliest_arrival": campus("12:30"), "finish_by": campus("14:00"), "visit_minutes": 20}


def event(kind, start, end, visitors, **values):
    return {"kind": kind, "starts_at": campus(start), "ends_at": campus(end),
            "additional_visitors": visitors, **values}


class IntegratedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = create_app({
            "TESTING": True, "DATABASE": Path(directory.name) / "integrated.sqlite3",
            "CLOCK": lambda: parse_time(campus("12:30")), "ADMIN_TOKEN": "integration-test-token",
        })
        self.client = self.app.test_client()
        self.admin = {"Authorization": "Bearer integration-test-token"}
        result = self.app.test_cli_runner().invoke(args=["init-db"])
        self.assertEqual(result.exit_code, 0, result.output or result.exception)

    def simulate(self, adjustments):
        return self.client.post("/api/v1/simulations", json={
            "venue_id": "college-mess", "start": campus("12:30"), "end": campus("14:00"),
            "visit": VISIT, "adjustments": adjustments,
        })

    def test_presentation_planner_and_real_scenario_forecasts(self):
        response = self.client.post("/api/v1/visits/recommend", json={"venue_id": "college-mess", **VISIT})
        self.assertEqual(response.status_code, 200)
        plan = response.json["recommendation"]
        self.assertEqual(
            (plan["arrival_at"], plan["estimated_wait_minutes"], plan["finish_at"],
             plan["waiting_time_saved_minutes"], plan["deadline_buffer_minutes"]),
            ("2026-12-09T07:45:00Z", 4, "2026-12-09T08:09:00Z", 8, 21),
        )
        self.assertIn({
            "arrival_at": "2026-12-09T08:15:00Z", "expected_finish_at": "2026-12-09T08:37:00Z",
            "expected_return_at": "2026-12-09T08:37:00Z", "reason": "deadline_exceeded",
        }, response.json["rejected_slots"])
        cases = [
            ([], "07:45", 4),
            ([event("early_lecture_release", "12:20", "12:45", 8)], "07:45", 4),
            ([event("club_event", "13:15", "13:30", 28),
              event("club_event", "13:30", "13:45", 4)], "08:00", 7),
            ([event("canteen_closure", "13:00", "14:00", 96, redistribute_to="college-mess",
                    redistribution_fraction=0.75)], "07:00", 12),
        ]
        for events, time, wait in cases:
            with self.subTest(events=events):
                simulation = self.simulate(events)
                self.assertEqual(simulation.status_code, 200, simulation.json)
                result = simulation.json
                self.assertEqual(result["baseline_recommendation"], plan)
                self.assertEqual(result["simulated_recommendation"]["arrival_at"], f"2026-12-09T{time}:00Z")
                self.assertEqual(result["simulated_recommendation"]["estimated_wait_minutes"], wait)
        self.assertEqual(self.simulate([]).json["baseline_recommendation"], plan)

    def test_overlay_uses_core_preparation_and_rejects_visits_crossing_a_closure(self):
        response = self.simulate([{
            "starts_at": campus("13:32"), "ends_at": campus("13:40"), "is_closed": True,
        }])
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json["simulated_slots"][4]["is_closed"])
        self.assertEqual(response.json["simulated_recommendation"]["arrival_at"], "2026-12-09T07:30:00Z")
        response = self.client.post("/api/v1/simulations", json={
            "venue_id": "canteen", "start": VISIT["earliest_arrival"], "end": VISIT["finish_by"],
            "visit": VISIT, "adjustments": [],
        })
        self.assertEqual(response.json["baseline_recommendation"]["preparation_minutes"], 5)

    def test_booking_projection_change_cancel_and_demo_reset(self):
        url = "/api/v1/venues/sports-block/forecast"
        interval = {"start": campus("13:00"), "end": campus("13:15")}

        def slot():
            return self.client.get(url, query_string=interval).json["slots"][0]

        baseline = slot()
        booking = {"activity": "badminton", "starts_at": campus("13:00"), "ends_at": campus("13:30"),
                   "party_size": 4}
        created = self.client.post("/api/v1/bookings", json=booking)
        self.assertEqual(created.status_code, 201, created.json)
        self.assertEqual(self.client.post("/api/v1/bookings", json=booking).status_code, 409)
        projected = slot()
        self.assertGreater(projected["occupancy_pct"], baseline["occupancy_pct"])
        self.assertEqual(projected["explanation"]["booking_expected_attendance"], 3)
        self.assertEqual(projected["queue"]["units_available"], baseline["queue"]["units_available"] - 1)
        headers = {"Authorization": f"Bearer {created.json['owner_token']}"}
        booking_id = created.json["booking"]["id"]
        self.assertEqual(self.client.delete(f"/api/v1/bookings/{booking_id}", headers=headers).status_code, 200)
        self.assertEqual(slot(), baseline)
        self.assertEqual(self.client.post("/api/v1/bookings", json=booking).status_code, 201)
        with self.app.app_context(), db.get_db() as connection:
            venue = db.configured_venues(connection, slug="sports-block")
            connection.execute(
                "INSERT INTO booking_demand VALUES ('authorized-feed', ?, ?, ?, 5, 1, 0, 0)",
                (venue["id"], "2026-12-10T07:30:00Z", "2026-12-10T08:00:00Z"),
            )
        self.assertEqual(self.client.post("/api/v1/demo/reset").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/demo/reset", headers=self.admin).status_code, 200)
        self.assertEqual(slot(), baseline)
        with self.app.app_context():
            keys = [row[0] for row in db.get_db().execute("SELECT booking_key FROM booking_demand")]
        self.assertEqual(keys, ["authorized-feed"])

    def test_initialization_backfills_existing_demo_reservation_once(self):
        with self.app.app_context(), db.get_db() as connection:
            venue = db.configured_venues(connection, slug="sports-block")
            connection.execute(
                """
                INSERT INTO demo_sports_bookings
                    (venue_id, activity, owner_hash, starts_at, ends_at, party_size, created_at)
                VALUES (?, 'badminton', 'phase-a-owner', '2026-12-09T07:30:00Z',
                        '2026-12-09T08:00:00Z', 4, '2026-12-09T07:00:00Z')
                """,
                (venue["id"],),
            )
        for _ in range(2):
            result = self.app.test_cli_runner().invoke(args=["init-db"])
            self.assertEqual(result.exit_code, 0, result.output or result.exception)
        with self.app.app_context():
            rows = db.get_db().execute(
                "SELECT expected_attendance, units_reserved FROM booking_demand"
            ).fetchall()
        self.assertEqual([tuple(row) for row in rows], [(3, 1)])

    def test_public_feed_source_control_and_reset(self):
        report = self.client.post("/api/v1/venues/library/check-ins", json={
            "crowd_level": "extremely_crowded", "seats_available": 3,
        })
        self.assertEqual(report.status_code, 201)
        self.assertEqual(self.client.get("/api/v1/check-ins?venue_id=library").json, {"reports": [{
            "venue_id": "library", "crowd_level": "extremely_crowded", "starts_at": "2026-12-09T07:00:00Z",
            "report_count": 1,
        }]})
        self.assertEqual(self.client.get("/api/v1/check-ins?venue_id=unknown").status_code, 404)
        self.assertEqual(self.client.patch("/api/v1/sources/camera", json={"enabled": False}).status_code, 403)
        disabled = self.client.patch("/api/v1/sources/camera", headers=self.admin, json={"enabled": False})
        self.assertFalse(disabled.json["enabled"])
        self.assertTrue(self.client.get("/api/v1/notifications").json["forecast_alerts_available"])
        self.assertTrue(self.client.get("/api/v1/analytics").json["queue_forecast_available"])
        self.assertEqual(self.client.post("/api/v1/demo/reset", headers=self.admin).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/check-ins").json, {"reports": []})
        sources = self.client.get("/api/v1/sources").json["sources"]
        self.assertTrue(next(item for item in sources if item["source"] == "camera")["enabled"])
