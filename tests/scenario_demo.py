"""Executable synthetic presentation fixture. Run with PYTHONPATH=. python tests/scenario_demo.py."""

import json
from datetime import timedelta
from math import ceil

from queueless.services.advanced_inputs import SLOT, timestamp, times_between, utc_text
from queueless.services.scenarios import parse_adjustments, simulate

VENUE = {"slug": "college-mess", "capacity": 100, "service_rate_per_minute": 2}
START = timestamp("2026-12-09T12:30:00+05:30")
END = timestamp("2026-12-09T14:00:00+05:30")
PLAN = START, END, 20
OCCUPANCY = [82, 88, 70, 48, 56, 40]
QUEUES = [24, 32, 18, 8, 12, 4]


class PresentationAdapter:
    """Minimal injected stand-in for the core adapter, restricted to synthetic test data."""

    def forecast(self, venue_id, start, end, *, include_events=True):
        if venue_id != VENUE["slug"]:
            return []
        return [
            {
                "starts_at": utc_text(slot), "occupancy_pct": occupancy,
                "estimated_queue_people": queue, "estimated_wait_minutes": ceil(queue / 2),
                "is_closed": False,
            }
            for slot, occupancy, queue in zip(times_between(START, END), OCCUPANCY, QUEUES)
            if start <= slot < end
        ]

    def estimate_scenario_queue(self, venue_id, baseline, change):
        queue = baseline["estimated_queue_people"]
        if queue is not None:
            queue = max(0, queue + ceil(change.additional_visitors))
        return {
            "estimated_queue_people": queue,
            "estimated_wait_minutes": ceil(queue / change.service_rate)
            if queue is not None and change.service_rate is not None else None,
        }

    def recommend(self, venue_id, slots, earliest, finish_by, visit_minutes):
        eligible = []
        for slot in slots:
            arrival, wait = timestamp(slot["starts_at"]), slot["estimated_wait_minutes"]
            if slot["is_closed"] or wait is None or arrival < earliest:
                continue
            finish = arrival + timedelta(minutes=wait + visit_minutes)
            if finish > finish_by or any(
                closed["is_closed"] and arrival < timestamp(closed["starts_at"]) + SLOT
                and finish > timestamp(closed["starts_at"]) for closed in slots
            ):
                continue
            eligible.append((wait, arrival, finish))
        if not eligible:
            return {"recommendation": None, "reason": "no_feasible_slot"}
        wait, arrival, finish = min(eligible)
        return {
            "recommendation": {"arrival_at": utc_text(arrival), "estimated_wait_minutes": wait,
                               "finish_at": utc_text(finish)},
            "reason": None,
        }


def event(kind, start, end, visitors, **extra):
    return {
        "kind": kind,
        "starts_at": f"2026-12-09T{start}:00+05:30",
        "ends_at": f"2026-12-09T{end}:00+05:30",
        "additional_visitors": visitors,
        **extra,
    }


SCENARIOS = {
    "baseline": [],
    "early_lecture": [event("early_lecture_release", "12:20", "12:45", 6)],
    "club_event": [
        event("club_event", "13:15", "13:30", 10),
        event("club_event", "13:30", "13:45", 2),
    ],
    "canteen_closure": [
        event("canteen_closure", "13:00", "14:00", 24, redistribute_to="college-mess",
              redistribution_fraction=0.75),
    ],
}


def run_examples():
    adapter = PresentationAdapter()
    return {
        name: simulate(adapter, VENUE, START, END, parse_adjustments(events, VENUE["slug"]), PLAN)
        for name, events in SCENARIOS.items()
    }


if __name__ == "__main__":
    print(json.dumps({key: value["simulated_recommendation"] for key, value in run_examples().items()}, indent=2))
