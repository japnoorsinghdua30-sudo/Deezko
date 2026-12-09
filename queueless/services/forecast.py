"""Explainable weekday/slot forecasts and facility-specific service estimates."""

import json
import math
from collections import defaultdict
from datetime import timedelta
from statistics import mean

from .sources import SOURCES, community_observation, freshness, fuse, normalize
from .timing import CAMPUS, SLOT, campus_key, clamp, parse_time, slot_floor, slot_starts, timestamp


def overlap_minutes(start, end, other_start, other_end):
    return max(0, (min(end, other_end) - max(start, other_start)).total_seconds() / 60)


def opening_periods(hours, day):
    weekday = day.weekday()
    midnight = day.astimezone(CAMPUS).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        (midnight + timedelta(minutes=opens), midnight + timedelta(minutes=closes))
        for opens, closes in hours.get(weekday, ())
    )


def queue_wait(people_ahead, rate):
    if people_ahead is None or rate is None or rate <= 0:
        return None
    return math.ceil(people_ahead / rate)


def academic_demand(patterns, slot, capacity):
    if not capacity:
        return 0.0, []
    local = slot.astimezone(CAMPUS)
    weekday, minute = campus_key(slot)
    total, impacts = 0.0, []
    for row in patterns:
        if row["weekday"] != weekday or row["relevant_date"] not in (None, local.date().isoformat()):
            continue
        overlap = min(minute + 15, row["closes_minute"]) - max(minute, row["opens_minute"])
        if overlap <= 0:
            continue
        pp = 0 if row["baseline_included"] else 100 * row["batch_size"] * row["allocation"] * overlap / (15 * capacity)
        total += pp
        impacts.append({
            "kind": row["kind"], "baseline_included": bool(row["baseline_included"]),
            "simulated": bool(row["is_simulated"]), "unweighted_adjustment_pp": round(pp, 4),
        })
    return total, impacts


class Forecast:
    def __init__(self, venue, inputs, as_of, *, recent_weight=0.30):
        if not 0 <= recent_weight <= 1:
            raise ValueError("Recent forecast weight must be between zero and one.")
        self.venue = venue
        self.inputs = inputs
        self.as_of = as_of
        self.anchor = slot_floor(as_of)
        self.recent_weight = recent_weight
        self.capacity = venue["capacity"]
        self.settings = inputs["sources"]
        self.hours = defaultdict(list)
        for row in inputs["hours"]:
            self.hours[row["weekday"]].append((row["opens_minute"], row["closes_minute"]))
        self.history = defaultdict(list)
        for row in inputs["history"]:
            key = campus_key(slot_floor(parse_time(row["slot_start"])))
            if self.capacity and len(self.history[key]) < 8:
                self.history[key].append(clamp(100 * row["people_count"] / self.capacity))
        self.demo_history = {
            (row["weekday"], row["slot_minute"]): row for row in inputs["demo_history"]
        } if inputs["demo"] else {}
        self.events = [
            (parse_time(row["starts_at"]), parse_time(row["ends_at"]), row)
            for row in inputs["events"]
        ]
        self.bookings = [
            (parse_time(row["starts_at"]), parse_time(row["ends_at"]), row)
            for row in inputs["bookings"]
            if venue["slug"] == "sports-block" and (inputs["demo"] or not row["is_simulated"])
        ]
        self.academic = [row for row in inputs["academic"] if inputs["demo"] or not row["is_simulated"]]
        self.payments = inputs["payments"]
        if self.payments is None and venue["slug"] in {"college-mess", "canteen", "brew-bakes"}:
            baseline, kind = self.historical(self.anchor)
            if kind == "synthetic_history" and self.capacity:
                orders = max(1, round(self.capacity * baseline / 200))
                self.payments = {
                    "observed_at": timestamp(self.anchor), "order_count": orders,
                    "transaction_count": orders, "typical_order_count": orders,
                    "throughput_per_minute": None, "is_simulated": 1,
                }
        self.recent = fuse(self._observations(), self.settings, as_of)

    def historical(self, slot):
        key = campus_key(slot)
        if self.history[key]:
            return mean(self.history[key]), "observed_history"
        if key in self.demo_history:
            return self.demo_history[key]["occupancy_pct"], "synthetic_history"
        return None, None

    def _demo_observations(self):
        baseline, kind = self.historical(self.anchor)
        if kind != "synthetic_history" or not self.capacity or not self.is_open(self.anchor, self.anchor + SLOT):
            return {}
        people = round(self.capacity * baseline / 100)
        queue = self.demo_history[campus_key(self.anchor)]["queue_people"]
        metrics = {
            "gps": {"unique_inside": round(people / 2), "participation": 0.5},
            "scanning": {"previous_people": people, "entries": 5, "exits": 5},
            "camera": {"people_count": people, "queue_people": queue},
            "college_records": {"people_count": people},
        }
        return {
            name: normalize(name, payload, self.capacity, self.anchor, simulated=True)
            for name, payload in metrics.items()
        }

    def _observations(self):
        observations = self._demo_observations()
        for row in self.inputs["observations"]:
            try:
                observations[row["source"]] = normalize(
                    row["source"], json.loads(row["metrics"]), self.capacity,
                    parse_time(row["observed_at"]), coverage=row["coverage"],
                    quality=row["quality"], simulated=bool(row["is_simulated"]),
                )
            except (ValueError, TypeError):
                observations.pop(row["source"], None)
        community = community_observation(self.inputs["reports"], self.as_of)
        if community:
            observations["community"] = community
        return observations

    def is_open(self, start, end):
        if any(row["is_closed"] and begin < end and finish > start for begin, finish, row in self.events):
            return False
        cursor = start
        while cursor < end:
            local = cursor.astimezone(CAMPUS)
            containing = [close for opens, close in opening_periods(self.hours, local) if opens <= cursor < close]
            if not containing:
                return False
            cursor = max(containing)
        return True

    def booking_availability(self, start, end):
        units = self.venue["booking_units"]
        if not units:
            return None
        changes = defaultdict(int)
        for begins, finishes, row in self.bookings:
            if begins < end and finishes > start:
                changes[max(start, begins)] += row["units_reserved"]
                changes[min(end, finishes)] -= row["units_reserved"]
        running = peak = 0
        for moment in sorted(changes):
            running += changes[moment]
            peak = max(peak, running)
        return max(0, units - peak)

    def _strength(self, source):
        config = self.settings[source]
        return config["base_reliability"] if config["enabled"] else 0

    def _payments(self, slot, horizon):
        if self.payments is None:
            return 0.0, None, None
        observed = parse_time(self.payments["observed_at"])
        weight = freshness(SOURCES["payments"], observed, max(slot, self.as_of)) * self._strength("payments")
        if not weight:
            return 0.0, None, None
        typical = self.payments["typical_order_count"]
        deviation = (self.payments["order_count"] - typical) / typical
        # A completed order partly reflects the same customers as a crowd observation.
        adjustment = weight * clamp(10 * deviation, -10, 10) if horizon > 0 else 0
        return adjustment, self.payments["throughput_per_minute"], {
            "observed_at": timestamp(observed), "simulated": bool(self.payments["is_simulated"]),
            "effective_weight": round(weight, 4), "order_count": self.payments["order_count"],
            "typical_order_count": typical, "transaction_count": self.payments["transaction_count"],
        }

    def _queue(self, start, occupancy, baseline, decay, throughput, *, scenario=None, original=None):
        slug = self.venue["slug"]
        capacity = scenario.capacity if scenario else self.capacity
        rate = self.venue["service_rate_per_minute"]
        if scenario and scenario.rate_overridden:
            rate = scenario.service_rate
        prep = self.venue["preparation_minutes"] or 0
        if slug == "library":
            seats = self.recent["seats_available"] if start == self.anchor else None
            if scenario and (scenario.capacity != self.capacity or occupancy != original):
                seats = None
            if seats is None and occupancy is not None and capacity:
                seats = max(0, capacity - math.ceil(capacity * occupancy / 100))
            wait = None if seats is None else 0 if seats >= 1 else queue_wait(1, rate)
            return {
                "kind": "seat_turnover", "estimated_wait_minutes": wait,
                "seats_available": seats, "preparation_minutes": 0, "service_rate_per_minute": rate,
            }
        if slug == "sports-block":
            availability = self.booking_availability(start, start + SLOT)
            wait = None
            if availability is not None:
                for offset in range(0, 121, 15):
                    candidate = start + timedelta(minutes=offset)
                    if self.is_open(candidate, candidate + SLOT) and self.booking_availability(candidate, candidate + SLOT):
                        wait = offset
                        break
            return {
                "kind": "reservation_availability", "estimated_wait_minutes": wait,
                "units_available": availability, "preparation_minutes": 0,
            }
        if throughput is not None and not (scenario and scenario.rate_overridden):
            rate = throughput
        demo = self.demo_history.get(campus_key(start))
        queue = self._food_queue_level(demo, occupancy, baseline, capacity)
        method = "synthetic_queue_baseline" if demo is not None else "spillover_estimate"
        observed_queue = self.recent["queue_people"]
        if observed_queue is not None and decay > 0:
            anchor_demo = self.demo_history.get(campus_key(self.anchor))
            anchor_queue = (
                anchor_demo["queue_people"] if anchor_demo is not None
                else self._food_queue_prior(self.historical(self.anchor)[0], self.capacity)
            )
            if queue is None or anchor_queue is None:
                queue = observed_queue * decay
            else:
                queue = max(0, queue + (observed_queue - anchor_queue) * decay)
            method = "projected_queue_measurement" if start != self.anchor else "queue_measurement"
            if start == self.anchor:
                queue = observed_queue
                if scenario:
                    original_level = self._food_queue_level(demo, original, baseline, self.capacity)
                    changed_level = self._food_queue_level(demo, occupancy, baseline, capacity)
                    if original_level is not None and changed_level is not None:
                        queue = max(0, observed_queue + changed_level - original_level)

        queue = round(queue, 6) if queue is not None else None
        wait = queue_wait(queue, rate)
        return {
            "kind": "serving_queue" if slug == "college-mess" else "ordering_queue",
            "method": method, "queue_people": round(queue, 4) if queue is not None else None,
            "estimated_wait_minutes": wait, "preparation_minutes": prep,
            "service_rate_per_minute": rate,
        }

    def _food_queue_level(self, demo, occupancy, baseline, capacity):
        if demo is None:
            return self._food_queue_prior(occupancy, capacity)
        queue = demo["queue_people"]
        if queue is not None and occupancy is not None and baseline is not None and capacity and self.capacity:
            queue = max(0, queue + (occupancy * capacity - baseline * self.capacity) / 400)
        return queue

    def _food_queue_prior(self, occupancy, capacity):
        if occupancy is None or not capacity:
            return None
        # Assume one in four people above 65% occupancy contribute to the food queue.
        return max(0, (occupancy - 65) * capacity / 400)

    def scenario_queue(self, slot, change):
        start = parse_time(slot["starts_at"])
        horizon = (start - self.anchor).total_seconds() / 60
        decay = 2 ** (-horizon / 60) if 0 <= horizon <= 180 else 0
        return self._queue(
            start, change.occupancy_pct, self.historical(start)[0], decay,
            slot.get("queue", {}).get("service_rate_per_minute"),
            scenario=change, original=slot["occupancy_pct"],
        )

    def slot(self, starts_at, *, current=False):
        end = starts_at + SLOT
        result = {
            "starts_at": timestamp(starts_at), "occupancy_pct": None, "estimated_wait_minutes": None,
            "is_closed": not (
                self.is_open(self.as_of, self.as_of + timedelta(seconds=1))
                if current else self.is_open(starts_at, end)
            ),
            "default_visit_minutes": self.venue["default_visit_minutes"],
        }
        if result["is_closed"]:
            result["explanation"] = {"summary": "Closed during this forecast interval.", "data_coverage": "Limited"}
            return result

        baseline, baseline_kind = self.historical(starts_at)
        recent = self.recent["occupancy"]
        anchor_baseline, _ = self.historical(self.anchor)
        horizon = (starts_at - self.anchor).total_seconds() / 60
        # The residual against the anchor's typical load halves each hour.
        # The target baseline already models typical arrivals and departures.
        decay = 2 ** (-horizon / 60) if 0 <= horizon <= 180 else 0
        expected_arrivals = expected_departures = None
        if self.capacity and baseline is not None and anchor_baseline is not None and horizon >= 0:
            anchor_people = self.capacity * anchor_baseline / 100
            target_people = self.capacity * baseline / 100
            dwell = self.venue["default_visit_minutes"] or 25
            expected_departures = max(anchor_people - target_people, anchor_people * -math.expm1(-horizon / dwell))
            expected_arrivals = target_people - (anchor_people - expected_departures)
        projected = None
        if recent is not None and decay:
            if expected_arrivals is not None:
                net_flow_pp = (expected_arrivals - expected_departures) * 100 / self.capacity
                projected = clamp(anchor_baseline + net_flow_pp + (recent - anchor_baseline) * decay)
            elif horizon <= 60:
                projected = recent
        history_weight, recent_weight = 0, 0
        if current and recent is not None:
            projected, recent_weight = recent, 1
        elif baseline is not None and projected is not None:
            history_weight, recent_weight = 1 - self.recent_weight, self.recent_weight
        elif baseline is not None:
            history_weight = 1
        elif projected is not None and self.recent_weight > 0:
            recent_weight = 1

        event_pp = sum(
            row["occupancy_delta_pp"] * overlap_minutes(starts_at, end, begin, finish) / 15
            for begin, finish, row in self.events if not row["is_closed"]
        ) if self.settings["college_records"]["enabled"] else 0.0
        academic_pp, academic = academic_demand(self.academic, starts_at, self.capacity)
        academic_pp = clamp(academic_pp, -30, 30) * self._strength("academic")
        attendants = sum(
            row["expected_attendance"] * overlap_minutes(starts_at, end, begin, finish) / 15
            for begin, finish, row in self.bookings
        )
        booking_pp = 100 * attendants / self.capacity * self._strength("bookings") if self.capacity else 0
        payment_pp, throughput, payment = self._payments(starts_at, horizon)
        adjustment = 0 if current and recent is not None else event_pp + academic_pp + booking_pp + payment_pp
        history_contribution = history_weight * (baseline or 0)
        recent_contribution = recent_weight * (projected or 0)
        occupancy = None
        if history_weight or recent_weight:
            occupancy = clamp(history_contribution + recent_contribution + adjustment)
            result["occupancy_pct"] = round(occupancy, 2)

        queue = self._queue(starts_at, occupancy, baseline, decay, throughput)
        result.update(estimated_wait_minutes=queue["estimated_wait_minutes"], queue=queue)
        used = [item for item in self.recent["contributions"] if item["status"] == "used"]
        newest = self.recent["latest_observation_at"]
        coverage = self.recent["data_coverage"] if recent_weight else "Limited"
        summary = "Insufficient occupancy data for this interval."
        if occupancy is not None:
            summary = (
                f"{occupancy:.1f}% estimated from {history_contribution:.1f} pp of historical occupancy, "
                f"{recent_contribution:.1f} pp of recent occupancy, and {adjustment:+.1f} pp of adjustments."
            )
        result["explanation"] = {
            "summary": summary, "data_coverage": coverage,
            "historical_baseline_pct": baseline, "historical_data_kind": baseline_kind,
            "historical_weight": history_weight, "historical_contribution_pp": round(history_contribution, 4),
            "recent_fused_pct": round(recent, 4) if recent is not None else None,
            "recent_projection_pct": round(projected, 4) if projected is not None else None,
            "recent_weight": recent_weight, "recent_contribution_pp": round(recent_contribution, 4),
            "expected_arrivals_people": round(expected_arrivals, 2) if expected_arrivals is not None else None,
            "expected_departures_people": round(expected_departures, 2) if expected_departures is not None else None,
            "recent_projection_decay": round(decay, 4),
            "event_adjustment_pp": round(event_pp, 4), "academic_adjustment_pp": round(academic_pp, 4),
            "academic_patterns": academic, "booking_expected_attendance": round(attendants, 2),
            "booking_adjustment_pp": round(booking_pp, 4), "payment_adjustment_pp": round(payment_pp, 4),
            "payment_signal": payment, "applied_adjustment_pp": round(adjustment, 4),
            "final_estimate_pct": result["occupancy_pct"],
            "latest_observation_at": timestamp(newest) if newest else None,
            "observation_age_minutes": round((self.as_of - newest).total_seconds() / 60, 2) if newest else None,
            "community_estimated_wait_minutes": self.recent["community_wait_minutes"],
            "source_disagreement_pp": self.recent["disagreement"], "sources": self.recent["contributions"],
            "simulated": (bool(history_weight and baseline_kind == "synthetic_history")
                          or bool(recent_weight and any(item["simulated"] for item in used))
                          or bool(adjustment and (
                              any(row["simulated"] and row["unweighted_adjustment_pp"] for row in academic)
                              or any(row["is_simulated"] and begins < end and finishes > starts_at
                                     for begins, finishes, row in self.bookings)
                              or bool(payment_pp and payment["simulated"])
                          ))
                          or bool(queue.get("method") == "synthetic_queue_baseline")),
        }
        return result

    def slots(self, start, end):
        return [self.slot(moment) for moment in slot_starts(start, end)]

    def source_status(self):
        observations = {item["source"]: item for item in self.recent["contributions"]}
        statuses = []
        for name, source in SOURCES.items():
            setting = self.settings[name]
            status = {
                "source": name, "kind": source.kind, **setting,
                "half_life_minutes": source.half_life or None,
                "expires_after_minutes": source.expiry or None,
                "status": "unavailable" if setting["enabled"] else "disabled",
            }
            status.update(observations.get(name, {}))
            if name == "bookings" and self.venue["booking_units"]:
                status.update(
                    status="configured" if setting["enabled"] else "disabled",
                    active_reservations=len(self.bookings),
                    simulated=any(row["is_simulated"] for _, _, row in self.bookings),
                )
            elif name == "academic" and self.academic:
                status.update(
                    status="configured" if setting["enabled"] else "disabled",
                    pattern_count=len(self.academic), simulated=any(row["is_simulated"] for row in self.academic),
                )
            elif name == "college_records" and not observations.get(name) and (self.events or self.hours):
                status.update(status="configured" if setting["enabled"] else "disabled",
                              operating_hours_configured=bool(self.hours), upcoming_events=len(self.events))
            elif name == "payments" and self.payments:
                observed = parse_time(self.payments["observed_at"])
                fresh = freshness(source, observed, self.as_of)
                status.update(
                    observed_at=timestamp(observed), simulated=bool(self.payments["is_simulated"]),
                    status=("disabled" if not setting["enabled"] else "available" if fresh else "stale"),
                )
            statuses.append(status)
        return statuses
