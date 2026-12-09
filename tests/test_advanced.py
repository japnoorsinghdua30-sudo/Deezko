import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta
from pathlib import Path
from threading import Barrier

from queueless import create_app
from queueless.db import get_db
from queueless.services.advanced_inputs import SLOT, timestamp, times_between, utc_text
from queueless.services.redistribution import illustrative_comparison
from queueless.services.sports_bookings import Activity, future_booking_demand
from scenario_demo import END, PLAN, SCENARIOS, START, PresentationAdapter, event, run_examples


class AlertAdapter(PresentationAdapter):
    def forecast(self, venue_id, start, end, *, include_events=True):
        slots = super().forecast(venue_id, start, end, include_events=include_events)
        if venue_id == "college-mess" and include_events:
            for slot in slots:
                if slot["starts_at"] == "2026-12-09T07:45:00Z":
                    slot["estimated_wait_minutes"] = 10
        return slots


class ForecastAlertsAdapter(PresentationAdapter):
    def forecast(self, venue_id, start, end, *, include_events=True):
        values = {
            "college-mess": [60, 75, 77, 75, 74],
            "brew-bakes": [70, 62, 42, 41, 41],
            "library": [78, 87, 90, 85, 84],
        }.get(venue_id, [])
        now = timestamp("2026-12-09T12:00:00+05:30")
        return [
            {"starts_at": utc_text(slot), "occupancy_pct": value,
             "estimated_queue_people": 4, "estimated_wait_minutes": 2, "is_closed": False}
            for slot, value in zip(times_between(now, now + len(values) * SLOT), values)
            if start <= slot < end
        ]


class AdvancedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.now = timestamp("2026-12-09T12:00:00+05:30")
        self.activities = {"badminton": Activity("Badminton", 4, 0.75), "squash": Activity("Squash", 2)}
        self.app = create_app({
            "TESTING": True,
            "DATABASE": Path(directory.name) / "test.sqlite3",
            "ADVANCED_CLOCK": lambda: self.now,
            "ADVANCED_CORE_ADAPTER": None,
            "DEMO_SPORTS_ACTIVITIES": self.activities,
            "DEMO_SPORTS_HOURS": {2: (time(7), time(21))},
        })
        self.client = self.app.test_client()
        result = self.app.test_cli_runner().invoke(args=["init-db"])
        self.assertEqual(result.exit_code, 0, result.exception or result.output)

    def booking(self, *, start="13:00", end="14:00", size=4, activity="badminton"):
        return {
            "activity": activity, "party_size": size,
            "starts_at": f"2026-12-09T{start}:00+05:30",
            "ends_at": f"2026-12-09T{end}:00+05:30",
        }

    def auth(self, response):
        return {"Authorization": "Bearer " + response.json["owner_token"]}

    def simulation(self, adjustments, **extra):
        return {
            "venue_id": "college-mess", "start": utc_text(START), "end": utc_text(END),
            "adjustments": adjustments,
            **extra,
        }

    def test_booking_ownership_creation_cancellation_and_availability(self):
        url = "/api/v1/bookings"
        created = self.client.post(url, json=self.booking())
        self.assertEqual(created.status_code, 201)
        self.assertTrue(created.json["simulated"])
        auth = self.auth(created)
        anonymous = self.client.get(url).json
        self.assertEqual(anonymous["bookings"], [])
        self.assertNotIn("owner_hash", str(anonymous))
        self.assertEqual(anonymous["reservation_dates"], ["2026-12-09", "2026-12-16"])
        slot = next(item for item in anonymous["activities"][0]["slots"]
                    if item["starts_at"] == "2026-12-09T07:30:00Z")
        self.assertEqual(slot["available_places"], 0)
        self.assertEqual(self.client.get(url, headers=auth).json["bookings"], [created.json["booking"]])
        other = self.client.post(url, json=self.booking(activity="squash", size=2))
        self.assertEqual(other.status_code, 201)
        path = f"{url}/{created.json['booking']['id']}"
        self.assertEqual(self.client.delete(path).status_code, 401)
        self.assertEqual(self.client.delete(path, headers=self.auth(other)).status_code, 404)
        cancelled = self.client.delete(path, headers=auth)
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json["booking"]["cancelled_at"], utc_text(self.now))
        self.assertEqual(self.client.delete(path, headers=auth).json, cancelled.json)
        self.assertEqual(self.client.post(url, json=self.booking()).status_code, 201)

    def test_booking_time_and_overlap_checks(self):
        url = "/api/v1/bookings"
        for values in (
            self.booking(start="20:30", end="21:30"),
            self.booking(start="13:15"),
            self.booking(start="11:30"),
            self.booking(activity="invalid"),
            self.booking(size=5),
            {**self.booking(), "starts_at": "2026-12-10T13:00:00+05:30",
             "ends_at": "2026-12-10T14:00:00+05:30"},
        ):
            with self.subTest(values=values):
                self.assertEqual(self.client.post(url, json=values).status_code, 400)
        closed = self.client.get(url, query_string={"date": "2026-12-10"}).json
        self.assertIsNone(closed["operating_hours"])
        first = self.client.post(url, json=self.booking(start="13:00", end="13:30", size=3))
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.client.post(url, json=self.booking(start="13:30", size=3)).status_code, 201)
        self.assertEqual(self.client.post(url, json=self.booking(size=2)).status_code, 409)
        # Each half hour has room for one person. The disjoint bookings do not consume six places at once.
        self.assertEqual(self.client.post(url, json=self.booking(size=1)).status_code, 201)
        self.assertEqual(self.client.post(url, json=self.booking(activity="squash", size=1),
                                         headers=self.auth(first)).status_code, 409)

    def test_competing_writes_cannot_overbook(self):
        barrier = Barrier(2)

        def book():
            client = self.app.test_client()
            barrier.wait(timeout=5)
            return client.post("/api/v1/bookings", json=self.booking()).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = [executor.submit(book) for _ in range(2)]
            self.assertEqual(sorted(future.result(timeout=10) for future in results), [201, 409])

    def test_facility_capacity_applies_across_different_activities(self):
        with self.app.app_context():
            connection = get_db()
            with connection:
                connection.execute("UPDATE venues SET capacity = 4 WHERE slug = 'sports-block'")
        url = "/api/v1/bookings"
        self.assertEqual(self.client.post(url, json=self.booking(size=3)).status_code, 201)
        self.assertEqual(self.client.post(url, json=self.booking(activity="squash", size=2)).status_code, 409)
        self.assertEqual(self.client.post(url, json=self.booking(activity="squash", size=1)).status_code, 201)

    def test_booking_demand_uses_reservations_and_separate_attendance(self):
        url = "/api/v1/bookings"
        created = self.client.post(url, json=self.booking(start="13:30"))
        self.client.post(url, json=self.booking(start="13:30", activity="squash", size=1))

        def demand():
            with self.app.app_context():
                connection = get_db()
                venue = connection.execute("SELECT id FROM venues WHERE slug = 'sports-block'").fetchone()
                return future_booking_demand(connection, venue["id"], START, END, self.activities)

        slots = demand()
        self.assertEqual([slot["reserved_places"] for slot in slots], [0, 0, 0, 0, 5, 5])
        self.assertEqual(slots[-1]["activities"]["badminton"]["expected_attendance"], 3)
        self.assertIsNone(slots[-1]["activities"]["squash"]["expected_attendance"])
        self.client.delete(f"{url}/{created.json['booking']['id']}", headers=self.auth(created))
        self.assertEqual([slot["reserved_places"] for slot in demand()], [0, 0, 0, 0, 1, 1])

    def test_simulation_validation_and_missing_core(self):
        url = "/api/v1/simulations"
        self.assertEqual(self.client.post(url, json=self.simulation([])).status_code, 503)
        for invalid in (
            self.simulation([{"starts_at": utc_text(START), "ends_at": utc_text(END), "is_closed": "false"}]),
            self.simulation([event("club_event", "13:00", "13:30", 1, severity=2)]),
            self.simulation([event("reduced_service_capacity", "13:00", "13:30", 0)]),
            self.simulation([event("canteen_closure", "13:00", "13:30", 5, is_closed=False)]),
            self.simulation([], end="2026-12-09T08:15:00+00:75"),
            self.simulation([], start="2026-12-09T07:01:00Z"),
        ):
            with self.subTest(invalid=invalid):
                result = self.client.post(url, json=invalid)
                self.assertEqual(result.status_code, 400)
                self.assertEqual(result.json["error"]["code"], "invalid_request")
        self.assertEqual(self.client.post(url, json=self.simulation([], venue_id="absent")).status_code, 404)
        self.assertEqual(self.client.post(url, json=self.simulation([
            event("club_event", "13:00", "13:30", 1, affected_venue_id="absent")
        ])).status_code, 404)

    def test_simulation_uses_actual_inputs_and_does_not_persist_them(self):
        self.app.config["ADVANCED_CORE_ADAPTER"] = PresentationAdapter()
        url = "/api/v1/simulations"
        with self.app.app_context():
            connection = get_db()
            with connection:
                connection.execute("UPDATE venues SET capacity = 100, service_rate_per_minute = 2 "
                                   "WHERE slug = 'college-mess'")
        payload = self.simulation([
            event("late_lecture_release", "13:09", "13:15", 4, severity=0.5, occupancy_delta_pp=10),
            event("additional_serving_counters", "13:00", "13:15", 0, service_rate_per_minute=5, capacity=200),
            event("library_exam_demand", "13:00", "13:15", 20, affected_venue_id="library"),
            event("club_event", "13:15", "13:30", 1, is_closed=True),
            event("club_event", "13:30", "13:45", 0, occupancy_delta_pp=40),
            event("club_event", "13:30", "13:45", 0, occupancy_delta_pp=40),
        ], visit={"earliest_arrival": utc_text(PLAN[0]), "finish_by": utc_text(PLAN[1]), "visit_minutes": PLAN[2]})
        with self.app.app_context():
            before = list(get_db().iterdump())
            response = self.client.post(url, json=payload)
            after = list(get_db().iterdump())
        self.assertEqual(before, after)
        self.assertEqual(response.status_code, 200)
        result = response.json
        self.assertEqual(result["baseline_slots"][2]["occupancy_pct"], 70)
        changed = result["simulated_slots"][2]
        self.assertEqual((changed["occupancy_pct"], changed["estimated_queue_people"],
                          changed["estimated_wait_minutes"]), (41, 20, 4))
        self.assertEqual(result["simulated_slots"][3], {
            "starts_at": "2026-12-09T07:45:00Z", "occupancy_pct": None, "is_closed": True,
            "estimated_queue_people": None, "estimated_wait_minutes": None,
        })
        self.assertEqual(result["simulated_slots"][4]["occupancy_pct"], 100)
        self.assertEqual(result["expected_completion_at"], result["simulated_recommendation"]["finish_at"])
        self.assertEqual(self.client.post(url, json=self.simulation([])).json["simulated_slots"],
                         result["baseline_slots"])

    def test_presentation_scenarios_are_calculated(self):
        expected = {
            "baseline": ("07:45", 4), "early_lecture": ("07:45", 4),
            "club_event": ("08:00", 7), "canteen_closure": ("07:00", 12),
        }
        for name, result in run_examples().items():
            with self.subTest(name=name):
                slot, wait = expected[name]
                advice = result["simulated_recommendation"]
                self.assertEqual(advice["arrival_at"], f"2026-12-09T{slot}:00Z")
                self.assertEqual(advice["estimated_wait_minutes"], wait)
        self.app.config["ADVANCED_CORE_ADAPTER"] = PresentationAdapter()
        with self.app.app_context():
            connection = get_db()
            with connection:
                connection.execute("UPDATE venues SET capacity = 100, service_rate_per_minute = 2 "
                                   "WHERE slug = 'college-mess'")
        outcome = self.client.post("/api/v1/simulations", json=self.simulation(SCENARIOS["club_event"],
            visit={"earliest_arrival": utc_text(START), "finish_by": utc_text(END), "visit_minutes": 20}))
        self.assertEqual(outcome.json["explanation"]["wait_change_minutes"], 3)

    def test_redistributes_with_background_fixed_visits_and_reservations(self):
        created = self.client.post("/api/v1/bookings", json=self.booking(size=2))
        self.assertEqual(created.status_code, 201)
        start = timestamp("2026-12-09T12:45:00+05:30")

        def slot(index):
            return utc_text(start + index * SLOT)

        data = {
            "venue_id": "sports-block", "start": slot(0), "end": slot(5), "capacity": 4,
            "service_rate_per_minute": 2, "background_occupancy": [0, 1, 1, 0, 0],
            "visits": [
                {"id": "fixed", "original_arrival": slot(1), "visit_minutes": 20},
                {"id": "flex", "original_arrival": slot(1), "visit_minutes": 20,
                 "earliest_arrival": slot(1), "finish_by": slot(5)},
                {"id": "trapped", "original_arrival": slot(1), "visit_minutes": 15,
                 "earliest_arrival": slot(1), "finish_by": slot(2)},
            ],
        }
        url = "/api/v1/redistribute"
        response = self.client.post(url, json=data)
        self.assertEqual(response.status_code, 200)
        result = response.json
        self.assertEqual(result["assignments"], {"fixed": slot(1), "flex": slot(3), "trapped": None})
        self.assertEqual(result["optimized_occupancy"], [0, 4, 4, 3, 3])
        self.assertEqual(result["reserved_places"], [0, 2, 2, 2, 2])
        self.assertEqual(result["unassigned_visit_ids"], ["trapped"])
        self.assertEqual(result["redistributed_visits"], 1)
        self.assertEqual(sum(result["optimized_distribution"]) + result["unassigned_demand"], 3)
        self.assertEqual(sum(result["original_distribution"]), 3)
        self.assertEqual(result["peak_reduction_pct"], 33.33)
        data["capacity"] = 5
        less_constrained = self.client.post(url, json=data).json
        self.assertEqual(less_constrained["unassigned_demand"], 0)
        self.assertNotEqual(less_constrained["peak_reduction_pct"], result["peak_reduction_pct"])

    def test_redistribution_validates_payload_and_preserves_existing_overload(self):
        fixed = {"id": "fixed", "original_arrival": utc_text(START), "visit_minutes": 15}
        data = {"venue_id": "college-mess", "start": utc_text(START), "end": utc_text(END),
                "capacity": 2, "background_occupancy": [3, 0, 0, 0, 0, 0], "visits": [fixed]}
        url = "/api/v1/redistribute"
        for bad in ({**data, "capacity": True}, {**data, "background_occupancy": [1]},
                    {**data, "visits": [fixed, fixed]}, {**data, "visits": [{"id": "incomplete"}]}):
            self.assertEqual(self.client.post(url, json=bad).status_code, 400)
        result = self.client.post(url, json=data).json
        self.assertEqual(result["optimized_occupancy"][0], 4)
        self.assertEqual(result["assignments"]["fixed"], utc_text(START))
        chart = illustrative_comparison()
        self.assertEqual(sum(chart["optimized_distribution"]), 240)
        self.assertEqual((chart["original_peak"], chart["optimized_peak"], chart["redistributed_visits"],
                          chart["peak_reduction_pct"], chart["slot_minutes"]), (80, 50, 40, 37.5, 20))

    def test_analytics_uses_aggregate_data(self):
        with self.app.app_context():
            connection = get_db()
            with connection:
                venue = connection.execute("SELECT id FROM venues WHERE slug = 'library'").fetchone()["id"]
                connection.execute("INSERT INTO occupancy_samples VALUES (?, ?, 18)",
                                   (venue, utc_text(self.now - SLOT)))
                connection.execute("INSERT INTO check_ins (venue_id, crowd_level, reported_at) VALUES (?, ?, ?)",
                                   (venue, "busy", utc_text(self.now - SLOT)))
        booking = self.client.post("/api/v1/bookings", json=self.booking())
        response = self.client.get("/api/v1/analytics", query_string={
            "start": utc_text(self.now - SLOT), "end": utc_text(self.now + 10 * SLOT),
        })
        self.assertEqual(response.status_code, 200)
        result = response.json
        library = next(row for row in result["venues"] if row["venue_id"] == "library")
        self.assertEqual(library["peak_people"], 18)
        self.assertEqual(library["historical_patterns"][0]["campus_time"], "11:45")
        self.assertEqual(library["source_health"]["community_reports"]["status"], "recent")
        self.assertEqual(library["community_reports"], {"busy": 1, "moderate": 0, "quiet": 0})
        self.assertFalse(result["queue_forecast_available"])
        self.assertEqual(result["sports_booking_activity"]["activities"][0]["bookings"], 1)
        self.assertNotIn(booking.json["owner_token"], response.get_data(as_text=True))

    def test_notifications_deduplicate_real_availability_changes(self):
        url = "/api/v1/bookings"
        group = [self.client.post(url, json=self.booking(size=2)) for _ in range(2)]
        for booking in group:
            result = self.client.delete(f"{url}/{booking.json['booking']['id']}", headers=self.auth(booking))
            self.assertEqual(result.status_code, 200)
        notifications = "/api/v1/notifications"
        first = self.client.get(notifications).json
        self.assertEqual(len(first["notifications"]), 1)
        notice = first["notifications"][0]
        self.assertTrue(notice["simulated"])
        self.assertEqual(first, self.client.get(notifications).json)
        self.assertEqual(self.client.get(notifications, query_string={"seen": notice["id"]}).json["notifications"], [])
        self.client.post(url, json=self.booking())
        self.assertEqual(self.client.get(notifications).json["notifications"], [])

    def test_forecast_alerts_and_aggregate_queue_trend_use_core_slots(self):
        self.app.config["ADVANCED_CORE_ADAPTER"] = ForecastAlertsAdapter()
        result = self.client.get("/api/v1/notifications").json
        self.assertTrue(result["forecast_alerts_available"])
        kinds = {item["kind"] for item in result["notifications"]}
        self.assertEqual(kinds, {"mess_increase", "quieter_period", "near_capacity"})
        analytics = self.client.get("/api/v1/analytics").json
        self.assertTrue(analytics["queue_forecast_available"])
        mess = next(venue for venue in analytics["venues"] if venue["venue_id"] == "college-mess")
        self.assertEqual(len(mess["estimated_queue_trend"]), 4)
        self.assertEqual(mess["estimated_queue_trend"][0]["estimated_wait_minutes"], 2)

    def test_notification_reports_actual_event_recommendation_change(self):
        self.app.config["ADVANCED_CORE_ADAPTER"] = AlertAdapter()
        with self.app.app_context():
            connection = get_db()
            with connection:
                venue = connection.execute("SELECT id FROM venues WHERE slug = 'college-mess'").fetchone()["id"]
                connection.execute(
                    """INSERT INTO campus_events (venue_id, label, starts_at, ends_at, occupancy_delta_pp)
                       VALUES (?, 'Club event', ?, ?, 10)""",
                    (venue, utc_text(START + 3 * SLOT), utc_text(START + 4 * SLOT)),
                )
        response = self.client.get("/api/v1/notifications", query_string={
            "venue_id": "college-mess", "earliest_arrival": utc_text(START),
            "finish_by": utc_text(END), "visit_minutes": "20",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["notifications"][0]["kind"], "event_changed_arrival")

    def test_advanced_routes_validate_json_and_body_size(self):
        url = "/api/v1/bookings"
        self.assertEqual(self.client.post(url, data="not json").status_code, 400)
        self.assertEqual(self.client.post(url, json=[]).status_code, 400)
        self.assertEqual(self.client.post(url, json={"data": "x" * (512 * 1024)}).status_code, 413)
