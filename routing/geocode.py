"""Address -> coordinates via the Nominatim (OpenStreetMap) geocoding API."""
import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "dog-walk-router/0.1 (personal project)"


class GeocodeError(Exception):
    pass


def geocode_address(address: str):
    """Return (lat, lon, display_name) for a free-text address string."""
    if not address or not address.strip():
        raise GeocodeError("Address is empty.")

    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={"q": address, "format": "json", "limit": 1},
            headers={"User-Agent": USER_AGENT},
            timeout=15,
        )
        resp.raise_for_status()
        results = resp.json()
    except requests.RequestException as exc:
        raise GeocodeError(f"Geocoding service unavailable: {exc}") from exc
    if not results:
        raise GeocodeError(f"Could not find a location for '{address}'.")

    top = results[0]
    return float(top["lat"]), float(top["lon"]), top.get("display_name", address)
