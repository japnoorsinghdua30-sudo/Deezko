import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from queueless import create_app
from queueless.db import get_db, record_observation
from queueless.services.forecast import academic_demand, queue_wait
from queueless.services.planning import quiet_windows
from queueless.services.sources import (
    Observation, aggregate_gps, community_observation, fuse, normalize, report_accuracy, reporter_reliability,
    scan_occupancy, source_configuration,
)
from queueless.services.timing import parse_time, timestamp

DEMO_START = "2026-12-09T12:30:00+05:30"
DEMO_END = "2026-12-09T14:00:00+05:30"
MESS = "/api/v1/venues/college-mess"
VENUES = ["brew-bakes", "canteen", "college-mess", "library", "sports-block"]


class AlgorithmTests(unittest.TestCase):
    def setUp(self):
        self.now = parse_time(DEMO_START)
        self.settings = source_configuration({})

    def test_normalization_and_scan_dwell(self):
        self.assertEqual(scan_occupancy(60, 20, exits=30), 50)
        self.assertEqual(scan_occupancy(10, 2, exits=20), 0)
        self.assertLess(scan_occupancy(0, 100, visit_minutes=10), 100)
        self.assertGreater(scan_occupancy(0, 100, visit_minutes=10), 0)
        camera = normalize("camera", {"people_count": 75, "queue_people": 4}, 100, self.now)
        gps = normalize("gps", {"unique_inside": 25, "participation": 0.5}, 100, self.now)
        self.assertEqual((camera.occupancy, camera.queue_people), (75, 4))
        self.assertEqual((gps.occupancy, gps.coverage), (50, 0.5))
        self.assertIsNone(normalize("camera", {"people_count": 2}, None, self.now).occupancy)
        with self.assertRaises(ValueError):
            normalize("gps", {"unique_inside": 12, "participation": 0}, 100, self.now)

    def test_geofence_deduplicates_consent_expiry_and_uncertainty(self):
        def reading(key, age, lat=28.005, accuracy=10, *, consent=True):
            return {
                "session_key": key, "observed_at": self.now - timedelta(minutes=age),
                "latitude": lat, "longitude": 77.005, "accuracy_m": accuracy, "consent": consent,
            }

        readings = [
            reading("active", 2), reading("active", 1),
            reading("left", 2), reading("left", 1, 28.02),
            reading("expired", 10), reading("declined", 0, consent=False),
            reading("uncertain", 0, 28.00001, accuracy=49),
        ]
        metrics, quality = aggregate_gps(readings, (28, 77, 28.01, 77.01), self.now, 0.5)
        self.assertEqual(metrics, {"unique_inside": 1, "participation": 0.5})
        self.assertAlmostEqual(quality, 0.6)
        self.assertIsNone(aggregate_gps([], (28, 77, 28.01, 77.01), self.now, 0.5))

    def test_fusion_effective_weights_correlation_and_disagreement(self):
        signals = {
            "camera": Observation("camera", self.now - timedelta(minutes=10), 70, 0.5, 0.8),
            "scanning": Observation("scanning", self.now, 40, 1, 1),
            "college_records": Observation("college_records", self.now, 40, 1, 1),
            "gps": Observation("gps", self.now - timedelta(minutes=26), 10, 1, 1),
        }
        result = fuse(signals, self.settings, self.now)
        weights = {item["source"]: item for item in result["contributions"]}
        self.assertAlmostEqual(weights["camera"]["effective_weight"], 0.9 * 0.5 * 0.5 * 0.8)
        self.assertAlmostEqual(weights["scanning"]["effective_weight"] + weights["college_records"]["effective_weight"], 0.85)
        self.assertEqual(weights["gps"]["status"], "stale")
        self.assertAlmostEqual(result["occupancy"], (40 * 0.85 + 70 * 0.18) / 1.03)
        self.settings["camera"]["enabled"] = False
        self.assertAlmostEqual(fuse(signals, self.settings, self.now)["occupancy"], 40)
        self.assertIsNone(fuse({}, self.settings, self.now)["occupancy"])
        conflicts = {
            "scanning": Observation("scanning", self.now, 0, 1, 1),
            "college_records": Observation("college_records", self.now, 0, 1, 1),
            "camera": Observation("camera", self.now, 100, 1, 1),
        }
        self.settings["camera"]["enabled"] = True
        self.assertEqual(fuse(conflicts, self.settings, self.now)["data_coverage"], "Limited")

    def test_report_reliability_neutral_smoothed_and_evidence_weighted(self):
        self.assertEqual(reporter_reliability(0, 0), 0.5)
        self.assertEqual(report_accuracy(75, 50), 0.75)
        self.assertEqual(report_accuracy(0, 100), 0)
        self.assertEqual(reporter_reliability(0.75, 1), 0.55)
        self.assertEqual(reporter_reliability(0, 1), 0.4)

    def test_community_weights_reports_and_suppresses_small_optional_aggregates(self):
        def report(reporter, level, age=0, score=0, evaluations=0, queue=None):
            return {
                "reporter_hash": reporter, "reported_at": timestamp(self.now - timedelta(minutes=age)),
                "crowd_level": level, "is_demo": 1, "queue_people": queue, "wait_minutes": None,
                "seats_available": None, "score_sum": score, "verified_count": evaluations,
            }

        rows = [report("a", "busy", score=3, evaluations=4, queue=10),
                report("b", "moderate"), report("c", "quiet", age=15),
                report("a", "quiet", age=30)]
        result = community_observation(rows, self.now)
        self.assertEqual(result.report_count, 3)
        self.assertAlmostEqual(result.occupancy, (75 * 0.625 + 50 * 0.5 + 25 * 0.25) / 1.375)
        self.assertIsNone(result.queue_people)

    def test_academic_demand_uses_allocation_and_skips_baseline_patterns(self):
        regular = {
            "weekday": 2, "kind": "lunch", "relevant_date": None, "opens_minute": 750,
            "closes_minute": 765, "batch_size": 100, "allocation": 0.4,
            "baseline_included": 1, "is_simulated": 0,
        }
        exceptional = {**regular, "kind": "exam", "baseline_included": 0, "closes_minute": 755}
        other_day = {**exceptional, "relevant_date": "2026-12-16"}
        pp, impacts = academic_demand([regular, exceptional, other_day], self.now, 100)
        self.assertAlmostEqual(pp, 40 / 3, places=3)
        self.assertEqual([item["kind"] for item in impacts], ["lunch", "exam"])
        self.assertEqual(impacts[0]["unweighted_adjustment_pp"], 0)

    def test_queue_rounding_and_zero_capacity(self):
        self.assertEqual(queue_wait(8, 2), 4)
        self.assertEqual(queue_wait(5, 2), 3)
        self.assertEqual(queue_wait(0, 2), 0)
        self.assertIsNone(queue_wait(0, 0))
        self.assertIsNone(queue_wait(8, None))
        self.assertIsNone(queue_wait(None, 2))

    def test_quiet_windows_break_at_gaps_closed_unknown_and_threshold(self):
        values = [(0, 40, False), (1, 45, False), (2, 50, False), (4, 35, False),
                  (5, 20, True), (6, None, False), (7, 30, False)]
        slots = [
            {
                "starts_at": timestamp(self.now + timedelta(minutes=15 * offset)),
                "occupancy_pct": occupancy, "is_closed": closed,
            }
            for offset, occupancy, closed in values
        ]
        windows = quiet_windows(slots, 50, self.now + timedelta(minutes=22))
        self.assertEqual([item["duration_minutes"] for item in windows], [30, 15, 15])
        self.assertEqual([item["remaining_minutes"] for item in windows], [15, 15, 15])
        self.assertEqual((windows[0]["minimum_occupancy_pct"], windows[0]["maximum_occupancy_pct"]), (40, 45))


class CoreApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "queue.sqlite3"
        self.now = parse_time("2026-12-09T12:15:00+05:30")
        self.app = create_app({
            "TESTING": True, "DATABASE": self.path, "CLOCK": lambda: self.now,
            "ADMIN_TOKEN": "test-only-administrative-token",
        })
        self.client = self.app.test_client()
        self.admin = {"Authorization": "Bearer test-only-administrative-token"}
        self.initialize()

    def initialize(self, *options):
        result = self.app.test_cli_runner().invoke(args=["init-db", *options])
        self.assertEqual(result.exit_code, 0, result.exception or result.output)

    def forecast(self, venue="college-mess", start=DEMO_START, end=DEMO_END):
        response = self.client.get(
            f"/api/v1/venues/{venue}/forecast", query_string={"start": start, "end": end},
        )
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["slots"]

    def plan(self, **changes):
        request = {"venue_id": "college-mess", "earliest_arrival": DEMO_START, "finish_by": DEMO_END, "visit_minutes": 20}
        response = self.client.post("/api/v1/visits/recommend", json={**request, **changes})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def insert_observation(self, source, metrics, *, age=0, key="example", venue="college-mess", **kwargs):
        with self.app.app_context(), get_db() as connection:
            venue_id = connection.execute("SELECT id FROM venues WHERE slug = ?", (venue,)).fetchone()[0]
            return record_observation(
                connection, venue_id, source, self.now - timedelta(minutes=age), key, metrics, **kwargs,
            )

    def test_demo_initialization_catalog_dashboard_and_all_five_venues(self):
        self.initialize()
        catalog = self.client.get("/api/v1/venues").json["venues"]
        self.assertEqual([venue["id"] for venue in catalog], VENUES)
        self.assertTrue(all(venue["capacity"] > 0 and venue["service_rate_per_minute"] > 0 for venue in catalog))
        dashboard = self.client.get("/api/v1/dashboard").json
        self.assertTrue(dashboard["demo"])
        self.assertEqual([venue["id"] for venue in dashboard["venues"]], VENUES)
        for slug in VENUES:
            with self.subTest(slug=slug):
                slot = self.forecast(slug)[0]
                self.assertIn("occupancy_pct", slot)
                self.assertIn("estimated_wait_minutes", slot)
                self.assertIsInstance(slot["is_closed"], bool)
                self.assertTrue(slot["explanation"]["simulated"])
                current = self.client.get(f"/api/v1/venues/{slug}/current").json
                self.assertEqual(current["venue_id"], slug)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM academic_patterns").fetchone()[0], 25)
            self.assertEqual(get_db().execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_legacy_database_migration_preserves_legacy_report_and_observed_history(self):
        self.path.unlink()
        connection = sqlite3.connect(self.path)
        connection.executescript(Path("queueless/schema.sql").read_text())
        with connection:
            connection.execute("UPDATE venues SET capacity = 120, service_rate_per_minute = 3 WHERE slug = 'college-mess'")
            venue_id = connection.execute("SELECT id FROM venues WHERE slug = 'college-mess'").fetchone()[0]
            connection.execute("INSERT INTO occupancy_samples VALUES (?, ?, ?)", (venue_id, "2026-12-02T07:00:00Z", 72))
            connection.execute("INSERT INTO check_ins VALUES (?, ?, ?, ?)", (42, venue_id, "quiet", timestamp(self.now)))
        connection.close()
        self.initialize()
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT id FROM check_ins").fetchone()[0], 42)
        first = self.forecast()[0]
        self.assertEqual(first["explanation"]["historical_baseline_pct"], 60)
        self.assertEqual(first["explanation"]["historical_data_kind"], "observed_history")

    def test_six_demo_values_recommendation_and_deadline_rejection(self):
        slots = self.forecast()
        self.assertEqual([(s["occupancy_pct"], s["estimated_wait_minutes"]) for s in slots],
                         [(82, 12), (88, 16), (70, 9), (48, 4), (56, 6), (40, 2)])
        self.assertEqual(slots, self.forecast())
        outcome = self.plan()
        choice = outcome["recommendation"]
        self.assertEqual(choice["arrival_at"], "2026-12-09T07:45:00Z")
        self.assertEqual(choice["estimated_wait_minutes"], 4)
        self.assertEqual(choice["finish_at"], "2026-12-09T08:09:00Z")
        self.assertEqual(choice["waiting_time_saved_minutes"], 8)
        self.assertEqual(choice["deadline_buffer_minutes"], 21)
        self.assertEqual(outcome["rejected_slots"][-1], {
            "arrival_at": "2026-12-09T08:15:00Z", "expected_finish_at": "2026-12-09T08:37:00Z",
            "expected_return_at": "2026-12-09T08:37:00Z", "reason": "deadline_exceeded",
        })
        later = self.plan(finish_by="2026-12-09T14:07:00+05:30")
        self.assertEqual(later["recommendation"]["arrival_at"], "2026-12-09T08:15:00Z")
        shorter = self.plan(visit_minutes=13)
        self.assertEqual(shorter["recommendation"]["arrival_at"], "2026-12-09T08:15:00Z")

    def test_travel_and_service_conditions_recalculate_the_choice(self):
        choice = self.plan(outbound_travel_minutes=15, return_travel_minutes=10)["recommendation"]
        self.assertEqual(choice["departure_at"], "2026-12-09T07:30:00Z")
        self.assertEqual(choice["return_at"], "2026-12-09T08:19:00Z")
        self.assertEqual(choice["deadline_buffer_minutes"], 11)
        self.assertEqual(self.plan(max_wait_minutes=3)["reason"], "no_feasible_slot")
        with self.app.app_context(), get_db() as connection:
            connection.execute("UPDATE venues SET service_rate_per_minute = 1 WHERE slug = 'college-mess'")
        self.assertEqual(self.plan()["recommendation"]["estimated_wait_minutes"], 8)
        with self.app.app_context(), get_db() as connection:
            connection.execute("UPDATE venues SET service_rate_per_minute = NULL WHERE slug = 'college-mess'")
        self.assertEqual(self.plan()["reason"], "insufficient_data")

    def test_closed_hours_and_closure_during_visit(self):
        closed, opened = self.forecast(start="2026-12-09T11:45:00+05:30", end="2026-12-09T12:15:00+05:30")
        self.assertTrue(closed["is_closed"])
        self.assertIsNone(closed["occupancy_pct"])
        self.assertIsNone(closed["estimated_wait_minutes"])
        self.assertFalse(opened["is_closed"])
        with self.app.app_context(), get_db() as connection:
            connection.execute(
                """
                INSERT INTO campus_events (venue_id, label, starts_at, ends_at, occupancy_delta_pp, is_closed)
                SELECT id, 'Maintenance', '2026-12-09T08:07:00Z', '2026-12-09T08:30:00Z', 0, 1
                FROM venues WHERE slug = 'college-mess'
                """
            )
        outcome = self.plan()
        self.assertEqual(outcome["recommendation"]["arrival_at"], "2026-12-09T07:30:00Z")
        self.assertEqual(outcome["rejected_slots"][0]["reason"], "facility_closed_before_finish")

    def test_forecast_clips_signed_events_and_uses_recent_current_data(self):
        self.now = parse_time("2026-12-09T12:32:00+05:30")
        self.insert_observation("camera", {"people_count": 120, "queue_people": 8})
        self.assertEqual(self.forecast()[0]["explanation"]["latest_observation_at"], timestamp(self.now))
        self.assertEqual(self.client.get(MESS + "/current").json["explanation"]["recent_weight"], 1)
        with self.app.app_context(), get_db() as connection:
            connection.executemany(
                """
                INSERT INTO campus_events (venue_id, label, starts_at, ends_at, occupancy_delta_pp)
                SELECT id, ?, ?, ?, ? FROM venues WHERE slug = 'college-mess'
                """,
                [("Overflow", "2026-12-09T07:00:00Z", "2026-12-09T07:15:00Z", 100),
                 ("Diversion", "2026-12-09T07:15:00Z", "2026-12-09T07:30:00Z", -100)],
            )
        first, second, *_ = self.forecast()
        self.assertEqual((first["occupancy_pct"], second["occupancy_pct"]), (100, 0))
        self.assertEqual(first["explanation"]["event_adjustment_pp"], 100)
        self.assertIsNotNone(second["explanation"]["expected_departures_people"])

    def test_missing_stale_sources_and_source_controls(self):
        self.insert_observation("camera", {"people_count": 20}, age=31)
        statuses = self.client.get("/api/v1/sources?venue_id=college-mess").json["sources"]
        self.assertEqual(len(statuses), 8)
        camera = next(item for item in statuses if item["source"] == "camera")
        self.assertEqual(camera["status"], "stale")
        self.assertEqual(camera["effective_weight"], 0)
        self.assertEqual(self.client.patch("/api/v1/sources/camera", json={"enabled": False}).status_code, 403)
        for source in ("camera", "gps", "scanning", "college_records"):
            response = self.client.patch(f"/api/v1/sources/{source}", headers=self.admin, json={"enabled": False})
            self.assertEqual(response.status_code, 200)
        slot = self.forecast()[0]
        self.assertEqual(slot["occupancy_pct"], 82)
        self.assertEqual(slot["explanation"]["historical_weight"], 1)
        self.assertEqual(slot["explanation"]["recent_weight"], 0)

    def test_venue_specific_service_booking_constraints_and_cancellations(self):
        canteen = self.forecast("canteen")[0]
        bakes = self.forecast("brew-bakes")[0]
        library = self.forecast("library")[0]
        self.assertEqual((canteen["queue"]["preparation_minutes"], bakes["queue"]["preparation_minutes"]), (5, 7))
        self.assertGreater(library["queue"]["seats_available"], 0)
        self.assertEqual(library["estimated_wait_minutes"], 0)
        with self.app.app_context(), get_db() as connection:
            connection.executemany(
                """
                INSERT INTO booking_demand
                    (booking_key, venue_id, starts_at, ends_at, expected_attendance, units_reserved, cancelled)
                SELECT ?, id, ?, ?, ?, ?, ? FROM venues WHERE slug = 'sports-block'
                """,
                [("active", "2026-12-09T07:00:00Z", "2026-12-09T07:30:00Z", 20, 4, 0),
                 ("cancelled", "2026-12-09T07:30:00Z", "2026-12-09T08:30:00Z", 60, 4, 1)],
            )
        reserved = self.forecast("sports-block")[0]
        self.assertEqual(reserved["estimated_wait_minutes"], 30)
        self.assertEqual(reserved["queue"]["units_available"], 0)
        self.assertEqual(reserved["explanation"]["booking_expected_attendance"], 20)
        advanced = self.plan(venue_id="sports-block")
        self.assertEqual(advanced["recommendation"]["arrival_at"], "2026-12-09T07:30:00Z")
        self.assertEqual(advanced["recommendation"]["estimated_wait_minutes"], 0)

    def test_academic_and_payment_signals_are_separate_from_fusion(self):
        with self.app.app_context(), get_db() as connection:
            connection.execute(
                """
                INSERT INTO academic_patterns
                    (venue_id, kind, weekday, opens_minute, closes_minute, batch_size, allocation, baseline_included)
                SELECT id, 'class_end', 2, 750, 765, 100, 0.2, 0 FROM venues WHERE slug = 'college-mess'
                """
            )
            connection.execute(
                """
                INSERT INTO transaction_activity
                    (venue_id, observed_at, order_count, transaction_count, typical_order_count, throughput_per_minute)
                SELECT id, ?, 40, 35, 20, 0 FROM venues WHERE slug = 'college-mess'
                """,
                (timestamp(self.now),),
            )
        slot = self.forecast()[0]
        explain = slot["explanation"]
        self.assertEqual(explain["academic_adjustment_pp"], 6.5)
        self.assertGreater(explain["payment_adjustment_pp"], 0)
        self.assertEqual(explain["payment_signal"]["transaction_count"], 35)
        self.assertIsNone(slot["estimated_wait_minutes"])
        self.assertNotIn("payments", [item["source"] for item in explain["sources"]])

    def test_check_in_privacy_rate_limit_and_independent_evaluation(self):
        user = self.client
        self.assertEqual(user.get("/api/v1/reporters/me").json, {"reliability": 0.5, "verified_reports": 0})
        submitted = user.post(MESS + "/check-ins", json={
            "crowd_level": "extremely_crowded", "queue_length": 12, "estimated_wait_minutes": 8, "seats_available": 0,
        })
        self.assertEqual(submitted.status_code, 201)
        self.assertEqual(set(submitted.json), {"id", "venue_id", "crowd_level", "reported_at"})
        self.assertIn("HttpOnly", submitted.headers["Set-Cookie"])
        limited = user.post(MESS + "/check-ins", json={"crowd_level": "moderate"})
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited.json["error"]["code"], "report_rate_limited")

        evaluation_url = f"/api/v1/check-ins/{submitted.json['id']}/evaluations"
        self.assertEqual(user.post(evaluation_url, json={"observation_id": 1}).status_code, 403)
        nonverified = self.insert_observation("camera", {"people_count": 100}, simulated=True, key="sim")
        self.assertEqual(user.post(evaluation_url, headers=self.admin, json={"observation_id": nonverified}).status_code, 422)
        wrong_venue = self.insert_observation("camera", {"people_count": 100}, verified=True, venue="library")
        self.assertEqual(user.post(evaluation_url, headers=self.admin, json={"observation_id": wrong_venue}).status_code, 422)
        verified = self.insert_observation("camera", {"people_count": 150}, verified=True)
        self.assertEqual(self.insert_observation("camera", {"people_count": 160}, verified=True), verified)
        self.assertEqual(user.post(evaluation_url, headers=self.admin, json={"observation_id": verified}).status_code, 201)
        self.assertEqual(user.post(evaluation_url, headers=self.admin, json={"observation_id": verified}).status_code, 409)
        self.assertEqual(user.get("/api/v1/reporters/me").json, {"reliability": 0.56, "verified_reports": 1})
        other = self.app.test_client()
        self.assertEqual(other.get("/api/v1/reporters/me").json, {"reliability": 0.5, "verified_reports": 0})
        community = next(
            item for item in user.get("/api/v1/sources?venue_id=college-mess").json["sources"] if item["source"] == "community"
        )
        self.assertEqual(community["report_count"], 1)
        self.assertNotIn("reliability", community)
        self.assertNotIn("reporter_hash", community)
        self.assertNotIn("quality_factor", community)
        self.now += timedelta(minutes=5)
        self.assertEqual(user.post(MESS + "/check-ins", json={"crowd_level": "very_quiet"}).status_code, 201)

    def test_quiet_windows_and_api_validation(self):
        window = {"start": DEMO_START, "end": DEMO_END}
        result = self.client.get(MESS + "/quiet-windows", query_string=window).json
        self.assertEqual(result["slot_minutes"], 15)
        self.assertEqual([row["duration_minutes"] for row in result["windows"]], [15, 15])
        self.assertEqual(self.client.get("/api/v1/venues/none/forecast", query_string=window).status_code, 404)
        for request in (
            {"start": DEMO_START, "end": DEMO_START},
            {"start": "2026-12-09T12:31:00+05:30", "end": DEMO_END},
            {"start": "2026-12-09T12:30:00", "end": DEMO_END},
            {"start": DEMO_START, "end": "2026-12-17T14:00:00+05:30"},
        ):
            response = self.client.get(MESS + "/forecast", query_string=request)
            self.assertEqual((response.status_code, response.json["error"]["code"]), (400, "invalid_request"))
        self.assertEqual(self.client.post("/api/v1/visits/recommend", json={"venue_id": "college-mess"}).status_code, 400)
        self.assertEqual(self.client.post(MESS + "/check-ins", json={"crowd_level": "busy", "queue_length": True}).status_code, 400)

    def test_demo_reset_only_clears_core_demo_state(self):
        self.client.post(MESS + "/check-ins", json={"crowd_level": "busy"})
        self.insert_observation("camera", {"people_count": 150}, verified=True)
        self.insert_observation("camera", {"people_count": 100}, simulated=True, key="sim")
        self.client.patch("/api/v1/sources/camera", headers=self.admin, json={"enabled": False})
        self.assertEqual(self.client.post("/api/v1/demo/reset").status_code, 403)
        for _ in range(2):
            self.assertEqual(self.client.post("/api/v1/demo/reset", headers=self.admin).status_code, 200)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM occupancy_observations").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM check_ins").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM source_settings").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM academic_patterns").fetchone()[0], 25)

    def test_uninitialized_and_no_demo_instances(self):
        self.path.unlink()
        with self.assertLogs(self.app.logger, level="ERROR"):
            response = self.client.get("/api/v1/dashboard")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["error"]["code"], "database_unavailable")
        self.initialize("--no-demo")
        self.assertEqual(self.client.post("/api/v1/demo/reset", headers=self.admin).status_code, 409)
        dashboard = self.client.get("/api/v1/dashboard").json
        self.assertFalse(dashboard["demo"])
        self.assertIsNone(dashboard["venues"][0]["current"]["occupancy_pct"])
        with self.app.app_context(), get_db() as connection:
            connection.execute(
                """
                INSERT INTO operating_hours (venue_id, weekday, opens_minute, closes_minute)
                SELECT id, 2, 720, 900 FROM venues WHERE slug = 'college-mess'
                """
            )
        slots = self.forecast()
        self.assertFalse(slots[0]["is_closed"])
        self.assertIsNone(slots[0]["occupancy_pct"])
        self.assertEqual(self.plan()["reason"], "insufficient_data")
