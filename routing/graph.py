"""Build a walkable routing graph (+ green-space/amenity indexes) from raw Overpass JSON."""
from dataclasses import dataclass, field

from .geo import GridIndex, haversine_m
from .scoring import edge_cost_multiplier, green_score_from_distance, amenity_score_from_distance
from .overpass import WALKABLE_HIGHWAYS

GREEN_WAY_LANDUSE = {"grass", "forest", "meadow", "recreation_ground", "village_green"}
GREEN_WAY_NATURAL = {"wood", "grassland", "tree_row"}


@dataclass
class Edge:
    to: int
    length_m: float
    highway: str
    green_score: float
    amenity_score: float
    cost: float


@dataclass
class Graph:
    nodes: dict  # node_id -> (lat, lon)
    adj: dict = field(default_factory=dict)  # node_id -> list[Edge]
    amenity_points: list = field(default_factory=list)  # [{"lat","lon","kind"}]

    def find_nearest_node(self, lat, lon):
        best_id, best_d = None, float("inf")
        for nid, (nlat, nlon) in self.nodes.items():
            if nid not in self.adj or not self.adj[nid]:
                continue
            d = haversine_m(lat, lon, nlat, nlon)
            if d < best_d:
                best_id, best_d = nid, d
        return best_id, best_d


def _way_centroid(way, all_nodes):
    pts = [all_nodes[n] for n in way.get("nodes", []) if n in all_nodes]
    if not pts:
        return None
    lat = sum(p[0] for p in pts) / len(pts)
    lon = sum(p[1] for p in pts) / len(pts)
    return lat, lon


def build_graph(osm_data: dict) -> Graph:
    all_nodes = {}
    ways = []
    green_index = GridIndex(cell_m=40.0)
    amenity_index = GridIndex(cell_m=60.0)
    amenity_points = []

    for el in osm_data.get("elements", []):
        if el["type"] == "node":
            all_nodes[el["id"]] = (el["lat"], el["lon"])
            tags = el.get("tags", {})
            if tags.get("natural") == "tree":
                green_index.add(el["lat"], el["lon"])
            if tags.get("amenity") == "drinking_water":
                amenity_index.add(el["lat"], el["lon"])
                amenity_points.append({"lat": el["lat"], "lon": el["lon"], "kind": "drinking_water"})
            if tags.get("leisure") == "dog_park":
                amenity_index.add(el["lat"], el["lon"])
                amenity_points.append({"lat": el["lat"], "lon": el["lon"], "kind": "dog_park"})
        elif el["type"] == "way":
            ways.append(el)

    # Seed the green/amenity indexes from way vertices + centroids
    # (approximates footprints well enough for proximity scoring).
    for way in ways:
        tags = way.get("tags", {})
        is_green = (
            tags.get("leisure") == "park"
            or tags.get("landuse") in GREEN_WAY_LANDUSE
            or tags.get("natural") in GREEN_WAY_NATURAL
        )
        if is_green:
            for nid in way.get("nodes", []):
                if nid in all_nodes:
                    lat, lon = all_nodes[nid]
                    green_index.add(lat, lon)
        if tags.get("leisure") == "dog_park":
            centroid = _way_centroid(way, all_nodes)
            if centroid:
                amenity_index.add(*centroid)
                amenity_points.append({"lat": centroid[0], "lon": centroid[1], "kind": "dog_park"})

    graph = Graph(nodes=all_nodes, amenity_points=amenity_points)

    for way in ways:
        tags = way.get("tags", {})
        highway = tags.get("highway")
        if highway not in WALKABLE_HIGHWAYS:
            continue
        node_ids = way.get("nodes", [])
        for a, b in zip(node_ids, node_ids[1:]):
            if a not in all_nodes or b not in all_nodes:
                continue
            lat1, lon1 = all_nodes[a]
            lat2, lon2 = all_nodes[b]
            length_m = haversine_m(lat1, lon1, lat2, lon2)
            if length_m <= 0:
                continue
            mid_lat, mid_lon = (lat1 + lat2) / 2, (lon1 + lon2) / 2
            dist_to_green = green_index.nearest_dist(mid_lat, mid_lon, max_radius_m=60.0)
            green_score = green_score_from_distance(dist_to_green)
            dist_to_amenity = amenity_index.nearest_dist(mid_lat, mid_lon, max_radius_m=120.0)
            amenity_score = amenity_score_from_distance(dist_to_amenity)
            cost = length_m * edge_cost_multiplier(tags, green_score, amenity_score)

            graph.adj.setdefault(a, []).append(Edge(b, length_m, highway, green_score, amenity_score, cost))
            graph.adj.setdefault(b, []).append(Edge(a, length_m, highway, green_score, amenity_score, cost))

    return graph
