import logging
import os

import requests

GEOCODE_URL = "https://api.heigit.org/pelias/v1/search"
TIMEOUT_SECONDS = 8

logger = logging.getLogger(__name__)


class GeocodingError(Exception):
    """kind is "not_found" (the address is the problem) or
    "unavailable" (the service is the problem)."""

    def __init__(self, message, kind):
        super().__init__(message)
        self.message = message
        self.kind = kind


def geocode_address(address):
    api_key = os.getenv("ORS_API_KEY")
    if not api_key:
        logger.error("ORS_API_KEY is not set")
        raise GeocodingError("Address lookup is not set up yet.", "unavailable")

    params = {
        "text": address,
        "boundary.country": "US",
        "size": 1,
        "focus.point.lat": os.getenv("HOME_BASE_LAT", "32.6454"),
        "focus.point.lon": os.getenv("HOME_BASE_LON", "-85.3783"),
    }

    try:
        response = requests.get(
            GEOCODE_URL,
            params=params,
            headers={"Authorization": api_key},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.Timeout:
        logger.warning("Geocoding request timed out")
        raise GeocodingError("The address lookup service timed out.", "unavailable")
    except requests.RequestException:
        logger.exception("Geocoding request failed")
        raise GeocodingError("We couldn't reach the address lookup service.", "unavailable")

    if response.status_code == 429:
        logger.warning("Geocoding rate limit reached")
        raise GeocodingError("The daily address lookup limit has been reached.", "unavailable")
    if response.status_code in (401, 403):
        logger.error("Geocoding API key was rejected")
        raise GeocodingError("Address lookup is not set up correctly.", "unavailable")
    if response.status_code != 200:
        logger.error("Geocoding returned status %s: %s", response.status_code, response.text[:300])
        raise GeocodingError("The address lookup service had a problem.", "unavailable")

    try:
        features = response.json().get("features", [])
    except ValueError:
        logger.error("Geocoding response was not valid JSON")
        raise GeocodingError("The address lookup service had a problem.", "unavailable")

    if not features:
        raise GeocodingError(
            "We couldn't find that address. Check the spelling and include the city.",
            "not_found",
        )

    try:
        longitude, latitude = features[0]["geometry"]["coordinates"][:2]
        label = features[0].get("properties", {}).get("label", address)
    except (KeyError, TypeError, ValueError):
        logger.error("Geocoding response had an unexpected shape")
        raise GeocodingError("The address lookup service had a problem.", "unavailable")

    return {"latitude": latitude, "longitude": longitude, "label": label}
