import itertools
import logging
import os

import requests

MATRIX_URL = "https://api.heigit.org/openrouteservice/v2/matrix/driving-car"
TIMEOUT_SECONDS = 15
EXACT_LIMIT = 8
WINDOW_MINUTES = 30

logger = logging.getLogger(__name__)


class RoutingError(Exception):
    """kind is "unroutable" (the stops are the problem) or
    "unavailable" (the service is the problem)."""

    def __init__(self, message, kind):
        super().__init__(message)
        self.message = message
        self.kind = kind


def get_home_base():
    try:
        lat = float(os.getenv("HOME_BASE_LAT", "32.6454"))
        lon = float(os.getenv("HOME_BASE_LON", "-85.3783"))
    except ValueError:
        raise RoutingError("The home base location in the settings is not valid.", "unavailable")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise RoutingError("The home base location in the settings is not valid.", "unavailable")
    return lat, lon


def matrix_is_valid(matrix, size):
    return (
        isinstance(matrix, list)
        and len(matrix) == size
        and all(
            isinstance(row, list)
            and len(row) == size
            and all(isinstance(v, (int, float)) for v in row)
            for row in matrix
        )
    )


def fetch_matrix(points):
    """points is a list of (latitude, longitude). Returns (durations in
    seconds, distances in meters) as square lists indexed like points."""
    api_key = os.getenv("ORS_API_KEY")
    if not api_key:
        logger.error("ORS_API_KEY is not set")
        raise RoutingError("Route planning is not set up yet.", "unavailable")

    body = {
        "locations": [[lon, lat] for lat, lon in points],
        "metrics": ["duration", "distance"],
        "units": "m",
    }

    try:
        response = requests.post(
            MATRIX_URL,
            json=body,
            headers={"Authorization": api_key},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.Timeout:
        logger.warning("Matrix request timed out")
        raise RoutingError("The route service timed out. Try again in a moment.", "unavailable")
    except requests.RequestException:
        logger.exception("Matrix request failed")
        raise RoutingError("We couldn't reach the route service.", "unavailable")

    if response.status_code == 429:
        logger.warning("Matrix rate limit reached")
        raise RoutingError("The daily route planning limit has been reached.", "unavailable")
    if response.status_code in (401, 403):
        logger.error("Matrix API key was rejected")
        raise RoutingError("Route planning is not set up correctly.", "unavailable")
    if response.status_code in (400, 404):
        logger.error("Matrix request rejected: %s", response.text[:300])
        raise RoutingError(
            "One of the job locations isn't near a drivable road. "
            "Check the addresses and try again.",
            "unroutable",
        )
    if response.status_code != 200:
        logger.error("Matrix returned status %s: %s", response.status_code, response.text[:300])
        raise RoutingError("The route service had a problem.", "unavailable")

    try:
        data = response.json()
        durations = data["durations"]
        distances = data["distances"]
    except (ValueError, KeyError, TypeError):
        logger.error("Matrix response had an unexpected shape")
        raise RoutingError("The route service had a problem.", "unavailable")

    size = len(points)
    if not (matrix_is_valid(durations, size) and matrix_is_valid(distances, size)):
        logger.error("Matrix was incomplete (missing routes)")
        raise RoutingError(
            "Some of the stops can't be reached by road from each other.", "unroutable"
        )

    return durations, distances


def tour_cost(order, costs):
    path = [0] + order + [0]
    return sum(costs[a][b] for a, b in zip(path, path[1:]))


def nearest_neighbor(costs):
    unvisited = set(range(1, len(costs)))
    order = []
    current = 0
    while unvisited:
        nearest = min(unvisited, key=lambda stop: costs[current][stop])
        order.append(nearest)
        unvisited.remove(nearest)
        current = nearest
    return order


def two_opt(order, costs):
    best = order[:]
    best_cost = tour_cost(best, costs)
    improved = True
    while improved:
        improved = False
        for i in range(len(best) - 1):
            for j in range(i + 1, len(best)):
                candidate = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                candidate_cost = tour_cost(candidate, costs)
                if candidate_cost < best_cost - 1e-9:
                    best, best_cost, improved = candidate, candidate_cost, True
    return best


def best_order(costs):
    stops = list(range(1, len(costs)))
    if len(stops) <= EXACT_LIMIT:
        return list(min(itertools.permutations(stops), key=lambda order: tour_cost(list(order), costs)))

    greedy_order = nearest_neighbor(costs)
    start = min([stops, greedy_order], key=lambda order: tour_cost(order, costs))
    return two_opt(start, costs)


def plan_route(home, jobs):
    """home is (lat, lon). jobs is a list of dicts with id, latitude, longitude,
    in the order they were entered. The tour starts and ends at home."""
    points = [home] + [(job["latitude"], job["longitude"]) for job in jobs]
    durations, distances = fetch_matrix(points)

    order = best_order(durations)
    path = [0] + order + [0]
    legs = list(zip(path, path[1:]))

    leg_minutes = [durations[a][b] / 60 for a, b in legs]
    entry_order = list(range(1, len(points)))

    return {
        "stops": [
            {"job": jobs[index - 1], "drive_minutes": round(minutes, 1)}
            for index, minutes in zip(order, leg_minutes)
        ],
        "total_drive_minutes": round(sum(leg_minutes), 1),
        "total_distance_km": round(sum(distances[a][b] for a, b in legs) / 1000, 1),
        "baseline_drive_minutes": round(tour_cost(entry_order, durations) / 60, 1),
    }


def format_clock(minutes):
    minutes = int(round(minutes)) % 1440
    hour, minute = divmod(minutes, 60)
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12}:{minute:02d} {suffix}"


def format_duration(minutes):
    minutes = int(round(minutes))
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} h {rest} min"
    if hours:
        return f"{hours} h"
    return f"{rest} min"


def build_schedule(start_time, stops, total_drive_minutes):
    hour, minute = (int(part) for part in start_time.split(":"))
    start = hour * 60 + minute
    clock = start
    driven = 0
    rows = []
    for stop in stops:
        drive = stop["drive_minutes_from_previous"] or 0
        clock += drive
        driven += drive
        arrive = clock
        clock += stop["duration_minutes"]
        rows.append(
            {
                "arrive": format_clock(arrive),
                "depart": format_clock(clock),
                "drive": round(drive),
                "window": f"{format_clock(arrive)} to {format_clock(arrive + WINDOW_MINUTES)}",
            }
        )
    return_drive = max(total_drive_minutes - driven, 0)
    return {
        "start": format_clock(start),
        "rows": rows,
        "return_drive": round(return_drive),
        "finish": format_clock(clock + return_drive),
    }
