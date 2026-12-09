"""Use core forecasts, facility constraints, and planning for advanced routes."""

from .. import db
from .planning import recommend
from .timing import SLOT, parse_time, timestamp


class ForecastAdapter:
    def __init__(self, connection, now, read_forecast, forecast_as_of):
        self.connection = connection
        self.now = now
        self.read_forecast = read_forecast
        self.forecast_as_of = forecast_as_of
        self.forecasts = {}

    def forecast(self, venue_id, start, end, *, include_events=True):
        venue = db.configured_venues(self.connection, slug=venue_id)
        as_of = self.forecast_as_of(start, self.now)
        forecast = self.read_forecast(self.connection, venue, start, end, as_of, include_events=include_events)
        self.forecasts[venue_id] = forecast
        return [
            {**slot, "estimated_queue_people": slot.get("queue", {}).get("queue_people")}
            for slot in forecast.slots(start, end)
        ]

    def estimate_scenario_queue(self, venue_id, baseline, change):
        queue = self.forecasts[venue_id].scenario_queue(baseline, change)
        return {
            "estimated_queue_people": queue.get("queue_people"),
            "estimated_wait_minutes": queue["estimated_wait_minutes"],
            "queue": queue,
            "explanation": {
                **baseline["explanation"],
                "summary": "Forecast adjusted by hypothetical demand or operating conditions.",
                "final_estimate_pct": change.occupancy_pct,
                "simulated": True,
            },
        }

    def recommend(self, venue_id, slots, earliest, finish_by, visit_minutes):
        window = ScenarioWindow(self.forecasts[venue_id], slots)
        return recommend(window, earliest, finish_by, visit_minutes)


class ScenarioWindow:
    def __init__(self, forecast, slots):
        self.forecast = forecast
        self.by_start = {slot["starts_at"]: slot for slot in slots}
        self.closures = [parse_time(slot["starts_at"]) for slot in slots if slot["is_closed"]]

    def slot(self, moment):
        return self.by_start[timestamp(moment)]

    def is_open(self, start, end):
        return self.forecast.is_open(start, end) and all(
            close >= end or close + SLOT <= start for close in self.closures
        )

    def booking_availability(self, start, end):
        return self.forecast.booking_availability(start, end)
