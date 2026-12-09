"""Deterministic greedy assignment with capacity constraints across whole visits."""

from dataclasses import dataclass
from datetime import timedelta
from math import ceil

from .advanced_inputs import (
    SLOT, InvalidInput, array, grid_time, identifier, integer, object_value, timestamp,
    times_between, utc_text,
)

ILLUSTRATIVE_ARRIVALS = [20, 40, 80, 55, 30, 15]
ILLUSTRATIVE_REDISTRIBUTED = [30, 40, 50, 45, 40, 35]


def peak_reduction(before, after):
    return round(100 * (before - after) / before, 2) if before else 0.0


def illustrative_comparison():
    before, after = ILLUSTRATIVE_ARRIVALS, ILLUSTRATIVE_REDISTRIBUTED
    return {
        "illustrative": True,
        "slot_minutes": 20,
        "campus_times": ["12:00", "12:20", "12:40", "13:00", "13:20", "13:40"],
        "original_distribution": before.copy(),
        "optimized_distribution": after.copy(),
        "total_visits": sum(before),
        "original_peak": max(before),
        "optimized_peak": max(after),
        "redistributed_visits": sum(max(0, a - b) for a, b in zip(before, after)),
        "peak_reduction_pct": peak_reduction(max(before), max(after)),
    }


@dataclass
class Visit:
    id: str
    original: int
    span: int
    candidates: range | None


def parse_visits(values, start, end):
    count = (end - start) // SLOT
    visits = []
    ids = set()
    for entry in array(values, "visits", 1000):
        data = object_value(entry, "Visit")
        visit_id = identifier(data.get("id"), "visit id")
        if visit_id in ids:
            raise InvalidInput("Visit ids must be unique.")
        ids.add(visit_id)
        original = grid_time(data.get("original_arrival"))
        duration = timedelta(minutes=integer(data.get("visit_minutes"), "visit_minutes", 1, 1440))
        index = (original - start) // SLOT
        span = ceil(duration / SLOT)
        if index < 0 or index + span > count:
            raise InvalidInput("Original visits must fit within the redistribution horizon.")
        candidates = None
        if "earliest_arrival" in data or "finish_by" in data:
            earliest, deadline = timestamp(data.get("earliest_arrival")), timestamp(data.get("finish_by"))
            if earliest >= deadline:
                raise InvalidInput("A flexible visit window must be increasing.")
            first = max(0, -((start - earliest) // SLOT))
            last = min(count - span, (deadline - duration - start) // SLOT)
            candidates = range(first, last + 1)
        visits.append(Visit(visit_id, index, span, candidates))
    return visits


def occupancy_counts(values, count):
    if values is None:
        return [0] * count
    entries = array(values, "background_occupancy", count)
    if len(entries) != count:
        raise InvalidInput("background_occupancy must contain one count per slot.")
    return [integer(value, "background_occupancy count", 0) for value in entries]


def add_visit(arrivals, occupancy, index, span):
    arrivals[index] += 1
    for offset in range(index, index + span):
        occupancy[offset] += 1


def redistribute(start, end, capacity, service_rate, background, reserved, visits):
    count = len(background)
    base = [people + places for people, places in zip(background, reserved)]
    original_occupancy = base.copy()
    optimized_occupancy = base.copy()
    original_arrivals = [0] * count
    optimized_arrivals = [0] * count
    assignments = {}
    flexible = []
    for visit in visits:
        add_visit(original_arrivals, original_occupancy, visit.original, visit.span)
        if visit.candidates is None:
            add_visit(optimized_arrivals, optimized_occupancy, visit.original, visit.span)
            assignments[visit.id] = visit.original
        else:
            flexible.append(visit)

    throughput = service_rate * 15 if service_rate is not None else None

    def score(index, visit):
        loads = optimized_occupancy[index:index + visit.span]
        arrivals = optimized_arrivals[index] + 1
        service_pressure = arrivals / throughput if throughput else 0
        return (
            (max(loads) + 1) / capacity + service_pressure,
            sum(2 * load + 1 for load in loads),
            abs(index - visit.original),
            index,
        )

    for visit in sorted(flexible, key=lambda item: (len(item.candidates), -item.span, item.id)):
        eligible = (
            index for index in visit.candidates
            if all(people < capacity for people in optimized_occupancy[index:index + visit.span])
        )
        index = min(eligible, key=lambda candidate: score(candidate, visit), default=None)
        assignments[visit.id] = index
        if index is not None:
            add_visit(optimized_arrivals, optimized_occupancy, index, visit.span)

    times = [utc_text(slot) for slot in times_between(start, end)]
    original_peak, optimized_peak = max(original_occupancy, default=0), max(optimized_occupancy, default=0)
    unassigned = [visit.id for visit in visits if assignments[visit.id] is None]
    return {
        "slot_minutes": 15,
        "slots": times,
        "original_distribution": original_arrivals,
        "optimized_distribution": optimized_arrivals,
        "original_occupancy": original_occupancy,
        "optimized_occupancy": optimized_occupancy,
        "reserved_places": reserved,
        "total_visits": len(visits),
        "original_peak": original_peak,
        "optimized_peak": optimized_peak,
        "redistributed_visits": sum(
            assignments[visit.id] is not None and assignments[visit.id] != visit.original for visit in visits
        ),
        "unassigned_demand": len(unassigned),
        "unassigned_visit_ids": unassigned,
        "peak_reduction_pct": peak_reduction(original_peak, optimized_peak),
        "assignments": {key: times[index] if index is not None else None
                        for key, index in assignments.items()},
        "explanation": "Fixed visits and reservations consume capacity first. Flexible visits with fewer "
                       "candidate slots are placed first, using projected occupancy and arrival pressure. "
                       "A visit occupies every slot it touches and is unassigned if none fits.",
    }
