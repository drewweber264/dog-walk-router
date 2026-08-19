"""Fetch street network + green-space data from the Overpass API (OpenStreetMap)."""
import requests

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "dog-walk-router/0.1 (personal project)"

# Road types we're willing to route a pedestrian+dog down at all.
# (motorway / motorway_link excluded entirely - not walkable.)
WALKABLE_HIGHWAYS = (
    "residential", "living_street", "pedestrian", "footway", "path",
    "track", "unclassified", "service", "tertiary", "tertiary_link",
    "secondary", "secondary_link", "primary", "primary_link", "steps",
)


class OverpassError(Exception):
    pass


def fetch_osm_data(lat: float, lon: float, radius_m: float) -> dict:
    """Fetch walkable ways + green features within radius_m of (lat, lon)."""
    highway_regex = "^(" + "|".join(WALKABLE_HIGHWAYS) + ")$"
    query = f"""
    [out:json][timeout:30];
    (
      way["highway"~"{highway_regex}"]["foot"!~"^(no|private)$"](around:{radius_m},{lat},{lon});
      way["leisure"="park"](around:{radius_m},{lat},{lon});
      way["landuse"~"^(grass|forest|meadow|recreation_ground|village_green)$"](around:{radius_m},{lat},{lon});
      way["natural"~"^(wood|grassland|tree_row)$"](around:{radius_m},{lat},{lon});
      node["natural"="tree"](around:{radius_m},{lat},{lon});
      node["amenity"="drinking_water"](around:{radius_m},{lat},{lon});
      way["leisure"="dog_park"](around:{radius_m},{lat},{lon});
      node["leisure"="dog_park"](around:{radius_m},{lat},{lon});
    );
    out body;
    >;
    out skel qt;
    """
    try:
        resp = requests.post(
            OVERPASS_URL,
            data={"data": query},
            headers={"User-Agent": USER_AGENT},
            timeout=45,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise OverpassError(f"Overpass API request failed: {exc}") from exc

    data = resp.json()
    if not data.get("elements"):
        raise OverpassError("No street data found near that address.")
    return data
