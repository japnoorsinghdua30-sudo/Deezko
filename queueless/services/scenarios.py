"""Isolated scenario overlays using the core engine through an injected adapter."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from .advanced_inputs import (
    SLOT, InvalidInput, array, boolean, identifier, integer, number, object_value, timestamp,
    window,
)

CLOSURES = {"canteen_closure": "canteen", "brew_bakes_closure": "brew-bakes"}
EVENTS = {
    "early_lecture_release", "late_lecture_release", "large_lecture_batch", "club_event",
    "sports_tournament", "library_exam_demand", "additional_serving_counters",
    "reduced_service_capacity",
} | CLOSURES.keys()


class CoreAdapter(Protocol):
    def forecast(self, venue_id: str, start: datetime, end: datetime, *, include_events=True) -> list[dict]:
        """Return fresh API slot dictionaries including estimated_queue_people when known."""
        ...

    def estimate_scenario_queue(self, venue_id: str, baseline: dict, change: "SlotChange") -> dict:
        """Return estimated_queue_people and estimated_wait_minutes, nullable when unavailable."""
        ...

    def recommend(self, venue_id: str, slots: list[dict], earliest: datetime,
                  finish_by: datetime, visit_minutes: int) -> dict:
        """Return recommendation and reason using the supplied series, including closures."""
        ...


@dataclass(frozen=True)
class Adjustment:
    start: datetime
    end: datetime
    occupancy_delta_pp: float
    closed: bool
    affected_venue: str
    receiving_venue: str | None
    visitors: float
    redistribution_fraction: float
    service_rate: float | None
    capacity: int | None
    kind: str | None

    @classmethod
    def parse(cls, value, default_venue):
        data = object_value(value, "Adjustment")
        start, end = window(data, "starts_at", "ends_at", on_grid=False)
        kind = data.get("kind")
        if kind is not None and identifier(kind, "kind") not in EVENTS:
            raise InvalidInput("Unknown scenario event kind.")
        affected = identifier(data.get("affected_venue_id", CLOSURES.get(kind, default_venue)), "affected_venue_id")
        closed = boolean(data.get("is_closed", kind in CLOSURES), "is_closed")
        receiving = data.get("redistribute_to")
        if receiving is not None:
            receiving = identifier(receiving, "redistribute_to")
            if receiving == affected:
                raise InvalidInput("Redistribution must target a different venue.")
        if kind in CLOSURES and (not closed or affected != CLOSURES[kind]):
            raise InvalidInput("A closure event must close its named venue.")
        if "redistribution_fraction" in data and receiving is None:
            raise InvalidInput("redistribution_fraction requires redistribute_to.")
        severity = number(data.get("severity", 1), "severity", 0, 1)
        rate = data.get("service_rate_per_minute")
        capacity = data.get("capacity")
        if kind in {"additional_serving_counters", "reduced_service_capacity"} and rate is None and capacity is None:
            raise InvalidInput("A service event requires a service rate or capacity.")
        return cls(
            start, end,
            severity * number(data.get("occupancy_delta_pp", 0), "occupancy_delta_pp", -100, 100),
            closed, affected, receiving,
            severity * integer(data.get("additional_visitors", 0), "additional_visitors", 0),
            number(data.get("redistribution_fraction", 1), "redistribution_fraction", 0, 1),
            number(rate, "service_rate_per_minute", 0.001, 100_000) if rate is not None else None,
            integer(capacity, "capacity") if capacity is not None else None,
            kind,
        )


@dataclass(frozen=True)
class SlotChange:
    occupancy_pct: float | None
    occupancy_delta_pp: float
    additional_visitors: float
    original_capacity: int | None
    capacity: int | None
    original_service_rate: float | None
    service_rate: float | None
    rate_overridden: bool


def visit_plan(data):
    earliest, deadline = window(data, "earliest_arrival", "finish_by", on_grid=False)
    duration = integer(data.get("visit_minutes"), "visit_minutes", 1, 1440)
    return earliest, deadline, duration


def apply_adjustments(adapter, venue, baseline, adjustments):
    venue_id = venue["slug"]
    start = timestamp(baseline["starts_at"])
    slot = {**baseline, "estimated_queue_people": baseline.get("estimated_queue_people")}
    applicable = [
        event for event in adjustments
        if event.start < start + SLOT and event.end > start
        and venue_id in (event.affected_venue, event.receiving_venue)
    ]
    direct = [event for event in applicable if event.affected_venue == venue_id]
    if slot["is_closed"] or any(event.closed for event in direct):
        return {**slot, "is_closed": True, "occupancy_pct": None,
                "estimated_queue_people": None, "estimated_wait_minutes": None,
                **({"queue": {}, "explanation": {"summary": "Closed in this scenario.",
                                                   "data_coverage": "Limited", "simulated": True}}
                   if "explanation" in slot and not slot["is_closed"] else {})}

    original_capacity = venue["capacity"]
    original_rate = venue["service_rate_per_minute"]
    capacity, rate = original_capacity, original_rate
    for event in direct:
        if event.capacity is not None:
            capacity = event.capacity
        if event.service_rate is not None:
            rate = event.service_rate
    delta = sum(event.occupancy_delta_pp for event in direct)
    visitors = 0
    for event in applicable:
        diverted = event.visitors * event.redistribution_fraction if event.receiving_venue else 0
        visitors += event.visitors - diverted if event.affected_venue == venue_id else diverted
    rate_overridden = any(event.service_rate is not None for event in direct)
    if not (delta or visitors or capacity != original_capacity or rate_overridden):
        return slot

    occupancy = slot["occupancy_pct"]
    if occupancy is not None:
        if capacity is not None and original_capacity is not None:
            occupancy = occupancy * original_capacity / capacity + delta + 100 * visitors / capacity
        elif visitors or capacity != original_capacity:
            occupancy = None
        else:
            occupancy += delta
        if occupancy is not None:
            occupancy = min(100, max(0, occupancy))

    change = SlotChange(occupancy, delta, visitors, original_capacity, capacity, original_rate, rate,
                        rate_overridden)
    estimate = adapter.estimate_scenario_queue(venue_id, dict(baseline), change)
    return {
        **slot, **estimate, "occupancy_pct": occupancy,
    }


def parse_adjustments(value, venue_id):
    return [Adjustment.parse(event, venue_id) for event in array(value, "adjustments", 100)]


def simulate(adapter, venue, start, end, adjustments, plan=None):
    venue_id = venue["slug"]
    baseline = [
        {**slot, "estimated_queue_people": slot.get("estimated_queue_people")}
        for slot in adapter.forecast(venue_id, start, end)
    ]
    adjusted = [apply_adjustments(adapter, venue, slot, adjustments) for slot in baseline]
    result = {
        "venue_id": venue_id, "simulated": True, "slot_minutes": 15, "baseline_slots": baseline, "simulated_slots": adjusted,
        "explanation": {
            "changed_slots": sum(before != after for before, after in zip(baseline, adjusted)),
            "newly_closed_slots": sum(
                not before["is_closed"] and after["is_closed"] for before, after in zip(baseline, adjusted)
            ),
            "events": sorted({event.kind for event in adjustments if event.kind}),
            "rules": "Overlapping occupancy changes are summed. Closures take precedence. "
                     "Queue estimates and visit feasibility use the injected core adapter.",
        },
    }
    if plan is not None:
        for key, slots in (("baseline", baseline), ("simulated", adjusted)):
            recommendation = adapter.recommend(venue_id, [dict(slot) for slot in slots], *plan)
            result[f"{key}_recommendation"] = recommendation["recommendation"]
            result[f"{key}_reason"] = recommendation["reason"]
        selected = result["simulated_recommendation"]
        result["expected_completion_at"] = selected["finish_at"] if selected else None
        before = result["baseline_recommendation"]
        if before and selected:
            result["explanation"]["arrival_change_minutes"] = (
                timestamp(selected["arrival_at"]) - timestamp(before["arrival_at"])
            ) // timedelta(minutes=1)
            result["explanation"]["wait_change_minutes"] = (
                selected["estimated_wait_minutes"] - before["estimated_wait_minutes"]
            )
    return result
