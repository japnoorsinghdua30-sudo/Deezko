"""Generate and score time-grid visits and consecutive quiet windows."""

from datetime import timedelta

from .timing import SLOT, parse_time, slot_ceil, slot_floor, slot_starts, timestamp


def recommend(forecast, earliest, deadline, duration, outbound=0, return_trip=0, max_wait=None):
    start = slot_ceil(earliest + timedelta(minutes=outbound))
    feasible, rejected = [], []
    for arrival in slot_starts(start, deadline):
        slot = forecast.slot(arrival)
        queue = slot.get("queue", {})
        prep = queue.get("preparation_minutes", 0)
        wait = slot["estimated_wait_minutes"]
        earliest_return = arrival + timedelta(minutes=prep + duration + return_trip)
        checked_end = earliest_return - timedelta(minutes=return_trip)
        rejection = {"arrival_at": timestamp(arrival)}
        if slot["is_closed"] or not forecast.is_open(arrival, checked_end):
            rejection["reason"] = "facility_closed"
        elif earliest_return > deadline:
            rejection["reason"] = "deadline_exceeded"
            if wait is not None:
                rejection["expected_finish_at"] = timestamp(checked_end + timedelta(minutes=wait))
                rejection["expected_return_at"] = timestamp(earliest_return + timedelta(minutes=wait))
            else:
                rejection["earliest_possible_return_at"] = timestamp(earliest_return)
        elif wait is None:
            rejection["reason"] = (
                "booking_unavailable" if queue.get("units_available") == 0 else "wait_unavailable"
            )
        else:
            activity_start = arrival + timedelta(minutes=wait + prep)
            finish = activity_start + timedelta(minutes=duration)
            returned = finish + timedelta(minutes=return_trip)
            if returned > deadline:
                rejection.update(
                    reason="deadline_exceeded", expected_finish_at=timestamp(finish),
                    expected_return_at=timestamp(returned),
                )
            elif max_wait is not None and wait > max_wait:
                rejection["reason"] = "maximum_wait_exceeded"
            elif not forecast.is_open(arrival, finish):
                rejection["reason"] = "facility_closed_before_finish"
            elif forecast.booking_availability(activity_start, finish) == 0:
                rejection["reason"] = "booking_unavailable"
            else:
                feasible.append({
                    "arrival_at": timestamp(arrival),
                    "departure_at": timestamp(arrival - timedelta(minutes=outbound)),
                    "estimated_wait_minutes": wait, "preparation_minutes": prep,
                    "expected_occupancy_pct": slot["occupancy_pct"], "activity_minutes": duration,
                    "activity_starts_at": timestamp(activity_start), "finish_at": timestamp(finish),
                    "return_at": timestamp(returned),
                    "total_visit_minutes": wait + prep + duration,
                    "total_elapsed_minutes": outbound + wait + prep + duration + return_trip,
                    "deadline_buffer_minutes": int((deadline - returned).total_seconds() // 60),
                    "data_coverage": slot["explanation"]["data_coverage"],
                    "simulated": slot["explanation"]["simulated"],
                })
                continue
        rejected.append(rejection)

    if not feasible:
        reason = (
            "insufficient_data" if any(slot["reason"] == "wait_unavailable" for slot in rejected)
            else "no_feasible_slot"
        )
        explanation = (
            "An otherwise eligible slot had no usable wait estimate."
            if reason == "insufficient_data"
            else "No slot fits the deadline and the facility's operating constraints."
        )
        return {
            "recommendation": None, "reason": reason, "explanation": explanation,
            "alternatives": [], "rejected_slots": rejected,
        }

    earliest_wait = feasible[0]["estimated_wait_minutes"]
    feasible.sort(key=lambda visit: (visit["estimated_wait_minutes"], visit["arrival_at"]))
    for option in feasible:
        option["waiting_time_saved_minutes"] = earliest_wait - option["estimated_wait_minutes"]
    best, *alternatives = feasible
    explanation = (
        f"This slot has the shortest feasible wait ({best['estimated_wait_minutes']} min), "
        f"saves {best['waiting_time_saved_minutes']} min versus the earliest feasible arrival, "
        f"and leaves {best['deadline_buffer_minutes']} min before the deadline."
    )
    return {
        "recommendation": best, "reason": None, "explanation": explanation,
        "alternatives": alternatives, "rejected_slots": rejected,
    }


def quiet_windows(slots, threshold, as_of):
    now = slot_floor(as_of)
    windows, quiet = [], []

    def add_window():
        start = parse_time(quiet[0]["starts_at"])
        end = parse_time(quiet[-1]["starts_at"]) + SLOT
        occupancies = [item["occupancy_pct"] for item in quiet]
        windows.append({
            "starts_at": timestamp(start), "ends_at": timestamp(end),
            "duration_minutes": int((end - start).total_seconds() // 60),
            "remaining_minutes": max(0, int((end - max(start, now)).total_seconds() // 60)),
            "minimum_occupancy_pct": min(occupancies), "maximum_occupancy_pct": max(occupancies),
        })
        quiet.clear()

    for item in slots:
        occupancy = item["occupancy_pct"]
        if quiet and parse_time(item["starts_at"]) != parse_time(quiet[-1]["starts_at"]) + SLOT:
            add_window()
        if not item["is_closed"] and occupancy is not None and occupancy < threshold:
            quiet.append(item)
        elif quiet:
            add_window()
    if quiet:
        add_window()
    return windows
