"""Small geo helpers: distance math and a coarse spatial grid index."""
import math

EARTH_RADIUS_M = 6371000.0


def haversine_m(lat1, lon1, lat2, lon2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1, math.sqrt(a)))


class GridIndex:
    """Bucket lat/lon points into ~cell_m sized grid cells for fast-ish nearest search."""

    def __init__(self, cell_m: float = 80.0):
        self.cell_m = cell_m
        self.buckets: dict[tuple[int, int], list[tuple[float, float]]] = {}

    def _key(self, lat, lon):
        # Rough meters-per-degree conversion, fine at neighborhood scale.
        lat_deg_m = 111320.0
        lon_deg_m = 111320.0 * math.cos(math.radians(lat))
        row = int((lat * lat_deg_m) // self.cell_m)
        col = int((lon * lon_deg_m) // self.cell_m) if lon_deg_m else 0
        return row, col

    def add(self, lat, lon):
        self.buckets.setdefault(self._key(lat, lon), []).append((lat, lon))

    def nearest_dist(self, lat, lon, max_radius_m: float) -> float:
        """Approx distance to nearest indexed point, searching outward ring by ring."""
        if not self.buckets:
            return float("inf")
        row, col = self._key(lat, lon)
        best = float("inf")
        max_rings = max(1, int(max_radius_m // self.cell_m) + 1)
        for ring in range(max_rings + 1):
            found_any_cell = False
            for dr in range(-ring, ring + 1):
                for dc in range(-ring, ring + 1):
                    if max(abs(dr), abs(dc)) != ring:
                        continue
                    pts = self.buckets.get((row + dr, col + dc))
                    if not pts:
                        continue
                    found_any_cell = True
                    for plat, plon in pts:
                        d = haversine_m(lat, lon, plat, plon)
                        if d < best:
                            best = d
            # Once we've found something, one extra ring is enough to be safe
            # against points just across a cell boundary, then stop.
            if best < float("inf") and ring > 0:
                break
            if not found_any_cell and ring > 3 and best == float("inf"):
                continue
        return best
