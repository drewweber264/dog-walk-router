"""Scoring model: turns OSM tags into a routing cost.

Lower cost = more desirable for a dog walk. Cost is a multiplier on top of
the segment's real length in meters, so distance is never wildly distorted,
just nudged toward calmer, greener streets with better dog-walk amenities.
"""
import re

# Road-calmness penalty. 1.0 = baseline (quiet residential street).
# Higher = busier / less pleasant to walk a dog along.
HIGHWAY_PENALTY = {
    "living_street": 0.85,
    "pedestrian": 0.85,
    "footway": 0.85,
    "path": 0.9,
    "track": 0.95,
    "residential": 1.0,
    "unclassified": 1.15,
    "service": 1.2,
    "steps": 1.3,
    "tertiary_link": 1.3,
    "tertiary": 1.4,
    "secondary_link": 1.8,
    "secondary": 2.1,
    "primary_link": 2.4,
    "primary": 2.8,
}
DEFAULT_HIGHWAY_PENALTY = 1.5

# Highway types where "no sidewalk" actually matters (i.e. real traffic
# might be present). Paths/footways/etc. don't have sidewalks by definition.
ROAD_TYPES_NEEDING_SIDEWALK = {
    "residential", "unclassified", "tertiary", "tertiary_link",
    "secondary", "secondary_link", "primary", "primary_link", "service",
}

# Surfaces gentler on paws / generally quieter to walk.
SOFT_SURFACES = {"unpaved", "dirt", "grass", "ground", "gravel", "fine_gravel", "earth", "sand", "compacted"}

# Streets this calm or calmer count as "residential/calm" in the walk stats.
CALM_PENALTY_THRESHOLD = 1.15

# --- Green space (parks / trees / grass) proximity ---
GREEN_MAX_RADIUS_M = 60.0
GREEN_BASE = 1.3
GREEN_WEIGHT = 0.6

# --- Dog amenities (water fountains, dog parks) proximity ---
# Sparser than green features, so search a bit further and discount less
# aggressively (this is a nice-to-have nudge, not a primary factor).
AMENITY_MAX_RADIUS_M = 120.0
AMENITY_DISCOUNT = 0.15


def highway_penalty(highway_type: str) -> float:
    return HIGHWAY_PENALTY.get(highway_type, DEFAULT_HIGHWAY_PENALTY)


def is_calm(highway_type: str) -> bool:
    return highway_penalty(highway_type) <= CALM_PENALTY_THRESHOLD


def green_score_from_distance(dist_m: float) -> float:
    if dist_m >= GREEN_MAX_RADIUS_M:
        return 0.0
    return max(0.0, 1.0 - dist_m / GREEN_MAX_RADIUS_M)


def amenity_score_from_distance(dist_m: float) -> float:
    if dist_m >= AMENITY_MAX_RADIUS_M:
        return 0.0
    return max(0.0, 1.0 - dist_m / AMENITY_MAX_RADIUS_M)


_SPEED_RE = re.compile(r"(\d+)\s*(mph|km/h)?")


def parse_maxspeed_mph(raw) -> float | None:
    """Parse an OSM maxspeed tag ('30', '30 mph', '50 km/h', 'walk', ...)."""
    if not raw:
        return None
    raw = str(raw).strip().lower()
    if raw in ("walk", "signals", "none", "variable"):
        return None
    m = _SPEED_RE.match(raw)
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2) or "mph"
    return value if unit == "mph" else value * 0.621371


def tag_based_multiplier(tags: dict) -> float:
    """Extra multiplier (around 1.0) from maxspeed / sidewalk / surface / lit
    tags, layered on top of the base highway-class penalty."""
    highway = tags.get("highway")
    mult = 1.0

    speed = parse_maxspeed_mph(tags.get("maxspeed"))
    if speed is not None:
        # Baseline ~25mph residential. Each 10mph over adds ~15% penalty.
        mult *= max(0.8, 1.0 + (speed - 25) / 10 * 0.15)

    sidewalk = tags.get("sidewalk")
    if highway in ROAD_TYPES_NEEDING_SIDEWALK:
        if sidewalk in ("no", "none"):
            mult *= 1.4
        elif sidewalk in ("both", "left", "right", "yes", "separate"):
            mult *= 0.9

    surface = tags.get("surface")
    if surface in SOFT_SURFACES:
        mult *= 0.93

    lit = tags.get("lit")
    if lit == "yes":
        mult *= 0.97
    elif lit == "no":
        mult *= 1.03

    return mult


def edge_cost_multiplier(tags: dict, green_score: float, amenity_score: float) -> float:
    highway = tags.get("highway")
    penalty = highway_penalty(highway) * tag_based_multiplier(tags)
    green_factor = GREEN_BASE - GREEN_WEIGHT * green_score
    amenity_factor = 1.0 - AMENITY_DISCOUNT * amenity_score
    return penalty * green_factor * amenity_factor
